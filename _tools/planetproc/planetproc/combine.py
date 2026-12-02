"""Combined results: the frames of a night's captures of one planet stacked together.

Captures of the same planet taken minutes apart with the same camera and image scale are, to the
stacker, one long capture: their frames are pooled (stack.Pool), the best are chosen across all of
them, aligned and stacked. Noise falls with the number of frames, so a combined result is less
grainy than any one capture's.

What limits it is the planet's rotation: features near the centre of Jupiter's disc move about
0.2-0.3" a minute. The frames used must come from a window short enough that the rotation moves
the centre of the disc by no more than `combine.max_rotation_blur` times the blur measured in the
captures' stacks (its Gaussian sigma; stack._rotation_window picks the best such window). At 0.5
the finest detail the sharpening brings out (periods of about 1.3 sigma) loses at most about a
fifth of its contrast, at the centre of the disc only; for a 90 mm telescope on Jupiter that is a
window of 3-5 minutes. Longer spans need derotation, which this does not do.

    <library>\\_processed\\Jupiter\\2022-10-20\\combined_0207-0215_processed-<stamp>_v<version>\\

Each capture is still processed and kept on its own; a combined result is written beside them
when at least two captures contribute frames. Captures are left out when they are overexposed,
at another image scale (a Barlow), or their frames differ in colour pattern or bit depth.
"""
from __future__ import annotations

import datetime as dt
import math
import shutil
import time
import traceback
from pathlib import Path

import numpy as np

from . import __version__, stack
from astrocore.lucky import disctool as D
from astrocore.lucky import sources
from .config import planet_profile
from .events import TOOL


def _start_end(rec):
    t0 = sources.parse_iso_utc(rec.get("start_utc"))
    if t0 is None:
        return None, None
    return t0, t0 + float(rec.get("duration_s") or 0)


def candidates(recs, cfg) -> list[list[dict]]:
    """Groups (two or more) of captures that may be combined, judged from the catalogue alone: the
    same planet, night folder and camera, each starting within combine.max_gap_min of the end of
    the one before. Whether they really are combined is decided after they are processed."""
    cc = cfg["combine"]
    if not cc.get("enabled", True):
        return []
    gap = float(cc["max_gap_min"]) * 60.0
    by_key: dict = {}
    for r in recs:
        t0, _ = _start_end(r)
        if t0 is None:
            continue
        key = (r.get("planet"), str(Path(r["output"]).parent), r.get("camera"))
        by_key.setdefault(key, []).append(r)
    groups = []
    for rs in by_key.values():
        rs.sort(key=lambda r: _start_end(r)[0])
        cur = [rs[0]]
        for r in rs[1:]:
            if _start_end(r)[0] - max(_start_end(c)[1] for c in cur) <= gap:
                cur.append(r)
            else:
                groups.append(cur)
                cur = [r]
        groups.append(cur)
    return [g for g in groups if len(g) >= 2]


def split(members, cfg):
    """[(rec, result)] of one candidate group -> (sets to combine, [(id, why left out)]).
    Left out: captures that failed or are overexposed; the rest split by image scale (planet
    diameter within combine.max_scale_difference) and by frame format."""
    tol = float(cfg["combine"]["max_scale_difference"])
    left, ok = [], []
    for rec, res in members:
        c = res.get("_combine")
        if res.get("status") != "ok" or not c:
            left.append((rec["id"], f"not processed ({res.get('status')})"))
        elif c["overexposed"] or c["saturated"] > 0.05:
            left.append((rec["id"], "overexposed: no detail to add"))
        else:
            ok.append((rec, res))
    sets: list = []
    for rec, res in sorted(ok, key=lambda m: m[1]["_combine"]["diameter"]):
        c = res["_combine"]
        for st in sets:
            c0 = st[0][1]["_combine"]
            if tuple(c0["frames"]) == tuple(c["frames"]) and c["diameter"] <= c0["diameter"] * (1 + tol):
                st.append((rec, res))
                break
        else:
            sets.append([(rec, res)])
    out = []
    for st in sets:
        if len(st) >= 2:
            out.append(sorted(st, key=lambda m: _start_end(m[0])[0]))
        else:
            left.append((st[0][0]["id"], "no other capture at its image scale"))
    return out, left


def _hhmm(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H%M")


def base_folder(members) -> tuple[Path, str]:
    """(base folder, id) of a combined result: combined_<first start>-<last start> (UTC) beside
    the captures' own results."""
    recs = [m[0] for m in members]
    name = f"combined_{_hhmm(_start_end(recs[0])[0])}-{_hhmm(_start_end(recs[-1])[0])}"
    base = Path(recs[0]["output"]).parent / name
    rid = "/".join(Path(recs[0]["id"]).parent.parts + (name,))
    return base, rid


def record(members, rid, base) -> dict:
    """A catalogue-like record of a combined result (for session.json and the events)."""
    recs = [m[0] for m in members]
    t0 = _start_end(recs[0])[0]
    t1 = max(_start_end(r)[1] for r in recs)
    return {"id": rid, "planet": recs[0]["planet"], "kind": "combined", "camera": recs[0].get("camera"),
            "date": recs[0].get("date"), "start_utc": recs[0].get("start_utc"),
            "duration_s": round(t1 - t0, 1), "files": [f for r in recs for f in r.get("files") or []],
            "n_frames": sum(int(r.get("n_frames") or 0) for r in recs), "output": str(base),
            "members": [r["id"] for r in recs]}


def gear_of(members):
    """The gear record of a combined result: its first capture's (the captures share the camera and
    image scale), whole, so it reads like any capture's (gearcheck.summary, AstroProc)."""
    g = members[0][1].get("gear")
    return None if g is None else dict(g, mismatches=list(g.get("mismatches") or []))


def rotation_blur_px(members, cfg):
    """(rotation blur allowed, the stacks' blur), native pixels: combine.max_rotation_blur times
    the blur (Gaussian sigma) measured in the captures' own stacks."""
    sig = [m[1]["_combine"]["psf_sigma_native"] for m in members if m[1]["_combine"]["psf_sigma_native"] > 0]
    sigma = float(np.median(sig)) if sig else 2.0
    return float(cfg["combine"]["max_rotation_blur"]) * sigma, sigma


def run(members, cfg, out, prog, write_outputs, reused=None, prev=None):
    """Stack the members' frames together into `out`. Returns the result (report.json)."""
    t0 = time.time()
    base, rid = base_folder(members)
    rec = record(members, rid, base)
    planet = rec["planet"]
    prof = planet_profile(cfg, planet)
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "files", "members")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=str(base),
                  previous=str(prev) if prev else None, warnings=[])
    gear = gear_of(members)
    if gear is not None:
        result["gear"] = gear
    fsets = []
    try:
        fsets = [stack.load_frameset(m[1]["_combine"]["work"]) for m in members]
        pool = stack.Pool(fsets)
        blur, sigma = rotation_blur_px(members, cfg)
        win = window_minutes(members, cfg)
        import copy
        ccfg = copy.deepcopy(cfg)
        ccfg["stack"]["max_rotation_smear_px"] = blur
        if ccfg["stack"]["keep_fraction"] in (None, "auto"):
            # as many frames as the captures kept on their own (the automatic share falls as a
            # capture gets longer, which would otherwise throw away half the noise gain)
            kn = [(float((m[1].get("stack") or {}).get("keep_fraction") or 0), f.n) for m, f in zip(members, fsets, strict=True)]
            if all(k > 0 for k, _ in kn):
                ccfg["stack"]["keep_fraction"] = sum(k * n for k, n in kn) / max(sum(n for _, n in kn), 1)
        prog.log(f"[{planet}] {rid}  ({len(members)} captures, {pool.n} frames; frames from a window of up to "
                 + (f"{win:.1f} min" if win else "any length")
                 + f": rotation {blur:.1f} px at most, {cfg['combine']['max_rotation_blur']:g} of the blur's "
                   f"{sigma:.1f} px)")
        sres, sinfo = stack.stack(pool, ccfg, prof, prog.log, prog.frames("aligning and stacking"))
        if sres is None:
            result.update(status="failed", reason=sinfo.get("reason"))
            return result
        used = np.asarray(sres["used"], int)
        per = np.bincount(pool.member_of[used], minlength=len(members))
        result["combined"] = {
            "captures": [{"id": m[0]["id"], "frames_used": int(per[k]), "frames": int(fsets[k].n),
                          "output": m[1].get("output")} for k, m in enumerate(members)],
            "rotation_blur_allowed_px": round(blur, 2), "blur_sigma_px": round(sigma, 2),
            "max_rotation_blur": cfg["combine"]["max_rotation_blur"],
            "window_allowed_min": round(win, 2) if win else None}
        result["stack"] = sinfo
        if int((per > 0).sum()) < 2:
            only = members[int(np.argmax(per))][0]["id"]
            result.update(status="nothing", reason=f"the frames used all came from one capture ({only}); "
                                                   "its own result is the combined one")
            return result
        Path(out).mkdir(parents=True, exist_ok=True)
        lossy = any(m[1]["_combine"]["lossy"] for m in members)
        write_outputs(result, Path(out), sres["image"], sres["noise"], sres["scale"], sres["best_frame"], sres,
                      gear, ccfg, planet, lossy, prog)
        result["status"] = "ok"
        prog.log(f"    combined {', '.join(f'{int(n)}' for n in per)} frames in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - a failed combination must not stop the run
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    finally:
        for f in fsets:
            D.release(f)
        result["elapsed_s"] = round(time.time() - t0, 1)
    return result


def cleanup(dirs, keep=False):
    if keep:
        return
    import gc
    gc.collect()                 # a Pool and its crops refer to each other: free them (Windows locks open files)
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)


def window_minutes(members, cfg):
    """How long a window the rotation allows (minutes), for messages."""
    blur, _ = rotation_blur_px(members, cfg)
    period = planet_profile(cfg, members[0][0]["planet"]).get("rotation_period_h") or 0
    d = float(np.median([m[1]["_combine"]["diameter"] for m in members]))
    if period <= 0 or d <= 0:
        return None
    return blur / (2 * math.pi / (period * 3600.0) * d / 2) / 60.0
