"""Steps 2-5 of locate, on a night's measurements (no image files are read here, so each step
can be tested on its own with made-up measurements):

* Night.batches / batch_info / star_systems: frames matched to their neighbours in time with the
  comet as a guide, runs of frames that share stars, runs joined into star systems;
* Night.comet_system: the system whose bright object moves fastest against its stars (others,
  e.g. a planet used for aiming, are left out);
* Night.alignment, sky_checks: each frame's star transform onto the reference; the ASTAP and
  Horizons checks (skycheck.py);
* Night.comet_path: the comet's path against the stars, alignments from the path for frames off it
  or without stars;
* Night.brightness, frame_list, motion: brightness scales, both transforms per frame, weights, and
  the comet's motion on the reference frame.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np

from astrocore import stack as _dstack
from astrocore import stars as _stars
from astrocore.values import to_float as _to_float

from .register import (_st, chance_limit, drop_sensor_artifacts, fit_track, guided_shift, guided_trials, refine,
                       unguided_trials)

from .measure import measure_frame


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def _minutes(ts: str, exp: float, t0: dt.datetime) -> float:
    t = dt.datetime.fromisoformat(ts) + dt.timedelta(seconds=(exp if math.isfinite(exp) else 0) / 2)
    return (t - t0).total_seconds() / 60.0


_EYE = np.array([[1.0, 0, 0], [0, 1.0, 0]])


def _h3(m) -> np.ndarray:
    return np.vstack([np.asarray(m, np.float64), [0, 0, 1]])


def _rotation(deg: float, scale: float = 1.0) -> np.ndarray:
    th = math.radians(deg)
    return scale * np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])


class Alignment:
    """Each frame's star transform onto the reference frame, and how it was found."""

    def __init__(self, ref: str, star_m: dict, method: dict, nmatch: dict):
        self.ref, self.star_m, self.method, self.nmatch = ref, star_m, method, nmatch


class Night:
    """One night's measured frames while they are aligned: times, stars, comet positions,
    the frames still in (good, in time order) and the ones left out (failed, with why)."""

    def __init__(self, res: dict, meta: dict, good: list[str], failed: dict, settings: dict, rep):
        self.res, self.meta, self.good, self.failed, self.rep = res, meta, good, failed, rep
        self.ls, self.ss = settings["locate"], settings["stack"]
        # times (minutes from the first frame, mid-exposure)
        self.t0 = min(dt.datetime.fromisoformat(meta[p]["timestamp"]) for p in good if meta[p]["timestamp"])
        self.tmin = {p: _minutes(meta[p]["timestamp"], _f(meta[p]["exposure_s"]), self.t0) for p in good}
        r0 = res[good[0]]
        self.shape_half = (r0["shape"][0] // 2, r0["shape"][1] // 2)
        self.st = {p: _st(res[p]["stars"]) for p in good}
        self.n_art = drop_sensor_artifacts(self.st, good)
        self.sxy = {p: np.column_stack([self.st[p]["x"], self.st[p]["y"]]) if self.st[p]["count"] else np.zeros((0, 2))
                    for p in good}
        self.nuc = {p: np.array([res[p]["comet"]["x"], res[p]["comet"]["y"]]) for p in good}
        self.order = sorted(good, key=lambda p: self.tmin[p])
        self.tol, self.mm = self.ls["match_tol_px"], self.ls["min_matches"]
        self.notes: list[str] = []
        self.chance_rejected: set[frozenset] = set()     # frame pairs whose match was no better than chance

    def drop(self, frames, why=None) -> None:
        """Leave frames out (why: one reason for all, or None when failed already says)."""
        for p in list(frames):
            if why is not None:
                self.failed[p] = why
            if p in self.good:
                self.good.remove(p)
        self.order = [p for p in self.order if p in self.good]

    def too_few(self) -> dict | None:
        if len(self.good) < self.ss["min_frames"]:
            return {"status": "too_few_frames", "frames": len(self.good), "failed": self.failed}
        return None

    # ----------------------------------------------------------------- frame pairs

    def pair(self, p: str, q: str, scan_rotation: bool = False):
        """Star transform p -> q and the number of matched stars, or (None, 0).

        First with the comet as a guide: the stars' shift is the comet's shift on the sensor plus
        the comet's own motion, which is small between frames close in time; the star patterns are
        correlated only within that window, so a few real stars among noise suffice. Then, without
        a guide, triangle patterns (needs more stars). Either way the match must have more stars
        than two unrelated fields would share by chance over that search (`_beats_chance`)."""
        ls, st, nuc, tmin, tol = self.ls, self.st, self.nuc, self.tmin, self.tol
        d0 = nuc[q] - nuc[p]
        win = min(400.0, 15.0 + ls["max_motion_px_min"] / 2 * abs(tmin[q] - tmin[p]))
        mg = ls["min_matches_guided"]
        m1, n1, rms1 = guided_shift(st[p], st[q], self.shape_half, d0, win, tol, mg, nuc[p])
        if m1 is not None and n1 >= mg and rms1 <= 0.5 * tol and \
                self._beats_chance(p, q, m1, guided_trials(win, tol, 1, self.shape_half)):
            return m1, int(n1)
        if scan_rotation:
            rmax = min(30.0, 2.0 + ls["max_rotation_deg_per_hour"] * abs(tmin[q] - tmin[p]) / 60.0)
            rots = np.arange(-rmax, rmax + 0.01, 1.5)
            m1, n1, rms1 = guided_shift(st[p], st[q], self.shape_half, d0, win, tol, mg, nuc[p], rots)
            if m1 is not None and n1 >= mg and rms1 <= 0.5 * tol and \
                    self._beats_chance(p, q, m1, guided_trials(win, tol, len(rots), self.shape_half)):
                return m1, int(n1)
        if st[p]["count"] >= 3 and st[q]["count"] >= 3:
            r = _stars.match(st[p], st[q], tol_px=tol, min_matches=max(self.mm, 8), scale_range=(0.97, 1.03))
            if r["ok"] and self._beats_chance(p, q, r["m"], unguided_trials(self.shape_half, tol)):
                return r["m"], int(r["matches"])
        return None, 0

    def _beats_chance(self, p: str, q: str, m, trials: float) -> bool:
        """Whether p -> q under m matches more stars than two unrelated star fields would by chance
        anywhere in a search of `trials` offsets (a different object used for aiming or focusing
        has a field of its own; dense fields searched far apart in time share a few stars by
        chance). The pairs turned down are kept in `chance_rejected`."""
        alpha = self.ls.get("chance_alpha", 0.01)
        if not alpha:
            return True
        n, need = chance_limit(self.sxy[p], self.sxy[q], m, self.shape_half, self.tol, trials, alpha)
        if n >= need:
            return True
        self.chance_rejected.add(frozenset((p, q)))
        return False

    def speed(self, frames: list[str], mats: dict):
        """How fast the bright object moves against these frames' stars (full-res px/min) and
        the scatter about a straight path (full-res px), or (None, None) when it can't be told."""
        span = float(self.tmin[frames[-1]] - self.tmin[frames[0]])
        if len(frames) < 3 or span <= 0:
            return None, None
        t_arr = np.array([self.tmin[p] for p in frames])
        pos = np.array([_stars.apply(mats[p], self.nuc[p][None])[0] for p in frames])
        ft = fit_track(t_arr, pos, 1, self.ls["track_reject_px"] / 2)
        if ft is None:
            return None, None
        cxp, cyp, use, _ = ft
        r = np.hypot(np.polyval(cxp, t_arr) - pos[:, 0], np.polyval(cyp, t_arr) - pos[:, 1])[use]
        return (2 * math.hypot(cxp[0], cyp[0]) if len(cxp) > 1 else 0.0,
                2 * float(np.sqrt(np.mean(r ** 2))) if r.size else 0.0)

    # ----------------------------------------------------------------- 2a. batches

    def batches(self):
        """Runs of frames that share stars (a re-pointing or a different object breaks them),
        and each frame's link to an earlier frame of its run."""
        order = self.order
        link: dict[str, tuple[str, np.ndarray, int]] = {}
        root = {p: p for p in order}

        def find(p):
            while root[p] != p:
                root[p] = root[root[p]]
                p = root[p]
            return p
        for i, p in enumerate(order):
            self.rep.progress(i + 1, len(order), "matching stars between frames")
            for q in reversed(order[max(0, i - 3):i]):
                m, n = self.pair(p, q)
                if m is not None:
                    link[p] = (q, m, n)
                    root[find(p)] = find(q)
                    break
        groups: dict[str, list[str]] = {}
        for p in order:
            groups.setdefault(find(p), []).append(p)
        return sorted(groups.values(), key=lambda b: self.tmin[b[0]]), link

    # ----------------------------------------------------------------- 2b. each batch on its reference

    @staticmethod
    def _to_first(p: str, link: dict) -> np.ndarray:
        """Chained transform to the batch's first frame."""
        m = _EYE
        while p in link:
            q, mq, _ = link[p]
            m = (_h3(mq) @ _h3(m))[:2]
            p = q
        return m

    def _smooth_rotation(self, members: list[str], bref: str, mats: dict, nm: dict):
        """Frames with few matched stars take the rotation fitted against time over the batch."""
        tmin = self.tmin
        firm = [p for p in members if p != bref and p in mats and nm.get(p, 0) >= 3]
        if len(firm) < 4:
            return None
        tf = np.array([tmin[p] for p in firm] + [tmin[bref]])
        rf = np.array([_stars.rotation_of(mats[p]) for p in firm] + [_stars.rotation_of(mats[bref])])
        wf = np.sqrt(np.array([nm[p] for p in firm] + [max(nm.values())], float))
        use = np.ones(len(tf), bool)
        cr = None
        for _ in range(5):
            cr = np.polyfit(tf[use], rf[use], 1, w=wf[use]) if np.ptp(tf[use]) > 0 else \
                np.array([0.0, float(np.median(rf[use]))])
            dev = np.abs(np.polyval(cr, tf) - rf)
            sc = 1.4826 * float(np.median(dev[use])) + 1e-4
            nu = dev <= 4 * sc
            if (nu == use).all():
                break
            use = nu
        sc_med = float(np.median([_stars.scale_of(mats[p]) for p in firm]))
        for p in members:
            if p == bref or p not in mats or not len(self.sxy[p]):
                continue
            a = _rotation(float(np.polyval(cr, tmin[p])), sc_med)
            m1, _, _ = refine(self.sxy[p], self.sxy[bref], np.hstack([a, mats[p][:, 2:3]]), self.tol, 2,
                              allow_rotation=False)
            if m1 is not None:
                mats[p] = m1
        return cr

    def batch_info(self, batches: list[list[str]], link: dict) -> list[dict]:
        """Each batch on its own reference frame, and how the object moves against its stars."""
        st, res = self.st, self.res
        binfo = []
        for b in batches:
            bref = max(b, key=lambda p: (min(st[p]["count"], 40), -(res[p]["comet"]["fwhm"]
                                                                     if math.isfinite(res[p]["comet"]["fwhm"]) else 99)))
            mats, meth, nm = {bref: _EYE.copy()}, {bref: "reference"}, {bref: int(st[bref]["count"])}
            inv_ref = np.linalg.inv(_h3(self._to_first(bref, link)))
            for p in b:
                if p == bref:
                    continue
                m, n = self.pair(p, bref)
                if m is not None:
                    mats[p], meth[p], nm[p] = m, "stars", n
                else:
                    mats[p], meth[p], nm[p] = (inv_ref @ _h3(self._to_first(p, link)))[:2], "stars (chained)", \
                        link[p][2] if p in link else 0
            self._smooth_rotation(b, bref, mats, nm)
            info = {"frames": b, "ref": bref, "mats": mats, "method": meth, "nmatch": nm,
                    "span": float(self.tmin[b[-1]] - self.tmin[b[0]])}
            info["speed"], info["rms"] = self.speed(b, mats)
            binfo.append(info)
        return binfo

    # ----------------------------------------------------------------- 2c. star systems

    def star_systems(self, binfo: list[dict]) -> list[dict]:
        """Batches that share stars (found with the comet as a guide) are joined, so re-centring
        the comet doesn't split the night; a different object (a planet or star used for aiming
        or focusing) shares no stars with the comet's field and stays apart."""
        tmin = self.tmin
        sys_of = list(range(len(binfo)))                  # system id per batch
        to_root = [_EYE.copy() for _ in binfo]            # batch reference -> system reference
        order_b = sorted(range(len(binfo)), key=lambda i: (-len(binfo[i]["frames"]), -binfo[i]["span"]))
        for i in order_b:
            bi = binfo[i]
            if len(bi["frames"]) < 2:
                continue                                  # single frames: aligned later from the comet's path
            for j in order_b:
                if j == i or sys_of[j] == sys_of[i] or order_b.index(j) > order_b.index(i) or \
                        len(binfo[j]["frames"]) < 2:
                    continue
                bj = binfo[j]
                near_i = sorted(bi["frames"], key=lambda p: min(abs(tmin[p] - tmin[q]) for q in bj["frames"]))[:4]
                tries = [(bi["ref"], bj["ref"])] + \
                    [(p, q) for p in near_i for q in sorted(bj["frames"], key=lambda q: abs(tmin[q] - tmin[p]))[:3]]
                for ti, (p, q) in enumerate(tries):
                    m, n = self.pair(p, q, scan_rotation=ti < 2)
                    if m is None:
                        continue
                    # p (in batch i) -> q (in batch j) -> batch j's reference -> its system's reference
                    link_m = to_root[j] @ _h3(bj["mats"][q]) @ _h3(m) @ np.linalg.inv(_h3(bi["mats"][p]))
                    old, inv_i = sys_of[i], np.linalg.inv(_h3(to_root[i]))
                    for k in range(len(binfo)):
                        if sys_of[k] == old:
                            # batch k -> old system reference -> batch i reference -> the joined system
                            to_root[k] = (link_m @ inv_i @ _h3(to_root[k]))[:2]
                            sys_of[k] = sys_of[j]
                    break
                if sys_of[i] == sys_of[j]:
                    break
        systems: dict[int, dict] = {}
        for i, bi in enumerate(binfo):
            sd = systems.setdefault(sys_of[i], {"batches": [], "mats": {}, "method": {}, "nmatch": {}})
            sd["batches"].append(i)
            for p in bi["frames"]:
                sd["mats"][p] = (_h3(to_root[i]) @ _h3(bi["mats"][p]))[:2]
                sd["method"][p] = bi["method"][p] if bi["method"][p] != "reference" else "stars"
                sd["nmatch"][p] = bi["nmatch"].get(p, 0)
        for sid, sd in systems.items():
            fr = sorted(sd["mats"], key=lambda p: tmin[p])
            sd["frames"] = fr
            sd["ref"] = binfo[sid]["ref"] if sid < len(binfo) and sys_of[sid] == sid else fr[0]
            sd["span"] = float(tmin[fr[-1]] - tmin[fr[0]])
            sd["speed"], sd["rms"] = self.speed(fr, sd["mats"])
        return list(systems.values())

    def comet_system(self, systems: list[dict]) -> dict:
        """The comet's system: the one whose bright object moves fastest against its stars (a
        comet moves faster than the planets and, of course, the stars), among systems long enough
        to tell. Systems clearly slower are a different object: their frames are left out."""
        timed = [sd for sd in systems if sd["speed"] is not None and sd["span"] >= 5 and len(sd["frames"]) >= 3]
        if timed:
            main_s = max(timed, key=lambda sd: (sd["speed"], len(sd["frames"])))
        else:
            main_s = max(systems, key=lambda sd: (len(sd["frames"]), sd["span"]))
        v_main = main_s["speed"] or 0.0
        if main_s["speed"] is not None and v_main * main_s["span"] < max(3.0, 3 * (main_s["rms"] or 0)):
            self.notes.append(f"the comet hardly moves against the stars over {main_s['span']:.0f} min "
                              f"({v_main:.2f} px/min): the star and comet stacks will look alike")
        for sd in systems:
            if sd is main_s or sd["speed"] is None:
                continue
            if sd["span"] >= 5 and sd["speed"] < 0.4 * v_main and \
                    (v_main - sd["speed"]) * sd["span"] >= max(3.0, 4 * max(sd["rms"] or 0, main_s["rms"] or 0)):
                sd["not_comet"] = True
                self.drop(sd["frames"], f"not the comet: this bright object moves {sd['speed']:.2f} px/min against "
                                        f"the stars, the comet {v_main:.2f} (a planet or star used for aiming?)")
                self.notes.append(f"{len(sd['frames'])} frames {Path(sd['frames'][0]).name} .. "
                                  f"{Path(sd['frames'][-1]).name} show a different object (it moves "
                                  f"{sd['speed']:.2f} px/min against the stars, the comet {v_main:.2f}): left out. "
                                  f"Check them in contact_sheets; set cls to light in manifest.csv to keep them")
        return main_s

    def alignment(self, main_s: dict) -> Alignment:
        star_m = {p: m for p, m in main_s["mats"].items() if p in self.good}
        al = Alignment(main_s["ref"], star_m, {p: main_s["method"][p] for p in star_m},
                        {p: main_s["nmatch"][p] for p in star_m})
        al.method[al.ref] = "reference"
        return al

    # ----------------------------------------------------------------- 2d. sky checks

    def sky_checks(self, al: Alignment, settings: dict, session, cal_dir: Path, out: Path, library):
        """ASTAP: the comet where Horizons puts it; alignment through the sky. Returns the
        checks' result, a plate solve of the reference frame to reuse, and a result dict when
        too few frames are left."""
        from .skycheck import sky_checks
        ls, ss, meta, res = self.ls, self.ss, self.meta, self.res

        def remeasure(p, xy_full, r_half):
            return measure_frame(p, meta[p]["group"], str(cal_dir), {"found": True, "x": float(xy_full[0]),
                                                                   "y": float(xy_full[1])},
                                 ls, ss["saturation_level"], search_r=float(r_half), strict=True,
                                 trail_opts=_dstack.trail_options(ss))
        try:
            sc = sky_checks(settings, session, res, meta, self.order, self.tmin, self.t0, al.star_m, al.ref,
                            cal_dir, out, library, self.rep, remeasure)
        except Exception as e:  # noqa: BLE001
            self.notes.append(f"sky checks skipped ({type(e).__name__}: {e})")
            return None, None, None
        if sc is None or not sc["tried"]:
            return sc, None, None
        self.notes += sc["notes"]
        for p, new in sc["remeasured"].items():
            res[p] = new
            self.nuc[p] = np.array([new["comet"]["x"], new["comet"]["y"]])
        if sc["drop"]:
            p0 = next(iter(sc["drop"]))
            self.rep.warning(f"{len(sc['drop'])} frame{'s' if len(sc['drop']) > 1 else ''} left out, e.g. "
                             f"{Path(p0).name}: {sc['drop'][p0]}")
        for p, why in sc["drop"].items():
            self.drop([p], why)
            al.star_m.pop(p, None)
        if len(self.good) < ss["min_frames"]:
            self.notes.append(f"{len(sc['drop'])} frames don't show the comet")
            return sc, None, {**self.too_few(), "notes": self.notes}
        if al.ref in sc["drop"]:
            # the reference frame's object wasn't the comet: another frame becomes the reference
            new_ref = max((p for p in al.star_m),
                          key=lambda p: (self.st[p]["count"], -abs(self.tmin[p] - self.tmin[al.ref])), default=None)
            if new_ref is None:
                return sc, None, {"status": "too_few_frames", "frames": len(self.good), "failed": self.failed,
                                  "notes": self.notes}
            inv = np.linalg.inv(_h3(al.star_m[new_ref]))
            al.star_m = {p: (inv @ _h3(m))[:2] for p, m in al.star_m.items()}
            sc["sky_m"] = {}                            # expressed on the old reference: not used
            al.ref = new_ref
            self.notes.append(f"reference frame is now {Path(al.ref).name}")
        for p, (m, why) in sc["sky_m"].items():
            if p in self.good:
                al.star_m[p], al.method[p], al.nmatch[p] = np.asarray(m), why, 0
        al.method = {p: al.method.get(p, "stars") for p in al.star_m}
        al.method[al.ref] = "reference"
        al.nmatch = {p: al.nmatch.get(p, 0) for p in al.star_m}
        sky_pre = None
        if al.ref in sc["wcs"]:
            sh = res[al.ref]["shape"]
            sky_pre = (sc["wcs"][al.ref].scaled(2.0, 0.5), (sh[0], sh[1]))
        return sc, sky_pre, None

    # ----------------------------------------------------------------- 3. the comet's path

    def comet_path(self, al: Alignment):
        """The comet's path against the stars. Frames off the path, or not aligned on the stars,
        get their alignment from the path (stars matched again near where the path puts them).
        Returns the fitted track (or None), each frame's distance from it, the rotation fitted
        against time and the frames used for the fit."""
        ls, tmin, nuc, star_m, method, nmatch = self.ls, self.tmin, self.nuc, al.star_m, al.method, al.nmatch
        ref, sxy = al.ref, self.sxy
        have = [p for p in self.order if p in star_m]
        track = None
        if len(have) >= 3:
            t_arr = np.array([tmin[p] for p in have])
            pos = np.array([_stars.apply(star_m[p], nuc[p][None])[0] for p in have])
            track = fit_track(t_arr, pos, ls["track_degree"], ls["track_reject_px"] / 2)
        resid: dict[str, float] = {}
        rot_fit = None
        if track is not None:
            cxp, cyp, use, deg = track
            for p, u in zip(have, use, strict=True):
                pp = _stars.apply(star_m[p], nuc[p][None])[0]
                resid[p] = 2 * float(math.hypot(np.polyval(cxp, tmin[p]) - pp[0], np.polyval(cyp, tmin[p]) - pp[1]))
                if not u and p != ref:
                    self.notes.append(f"{Path(p).name}: comet {resid[p]:.1f} px off its path: star alignment replaced")
                    del star_m[p]
                    method[p] = "path"
            inl = [p for p in have if p in star_m]
            ti = np.array([tmin[p] for p in inl])
            rot_fit = np.polyfit(ti, [_stars.rotation_of(star_m[p]) for p in inl], 1) if np.ptp(ti) > 0 else \
                np.array([0.0, float(np.median([_stars.rotation_of(star_m[p]) for p in inl]))])
            sc_all = float(np.median([_stars.scale_of(star_m[p]) for p in inl]))
            t_lo, t_hi = float(ti.min()), float(ti.max())
            margin = 0.15 * max(t_hi - t_lo, 1.0)
            for p in self.order:
                if p in star_m:
                    continue
                if not (t_lo - margin <= tmin[p] <= t_hi + margin):
                    method[p] = "comet only"
                    continue
                a = _rotation(float(np.polyval(rot_fit, tmin[p])), sc_all)
                target = np.array([np.polyval(cxp, tmin[p]), np.polyval(cyp, tmin[p])])
                m0 = np.hstack([a, (target - a @ nuc[p])[:, None]])
                # stars again, near where the path puts them
                m1, n1, _ = refine(sxy[p], sxy[ref], m0, 2 * self.tol, self.mm) if len(sxy[p]) else (None, 0, 0)
                if m1 is not None:
                    pp = _stars.apply(m1, nuc[p][None])[0]
                    if 2 * math.hypot(*(pp - target)) <= ls["track_reject_px"]:
                        star_m[p], method[p], nmatch[p] = m1, "stars (near path)", n1
                        continue
                star_m[p] = m0
                method[p] = "path"
                nmatch[p] = 0
        else:
            self.notes.append("too few frames could be aligned on the stars: comet-aligned stack only, no star stack")
        for p in self.order:
            if p not in star_m and method.get(p) != "comet only":
                method[p] = "comet only"
        return track, resid, rot_fit, have

    def frame_scales(self, al: Alignment) -> dict[str, tuple[float, int]]:
        """Each frame's own scale against the reference frame, (scale, matched stars): how much its
        stars must be enlarged to line up with the reference's (above 1: the frame's focal length was
        shorter). The alignment itself holds each run's scale at its median (smoothed with the
        rotation), so this fits a free rotation + scale + shift of the frame's stars onto the
        reference's, starting from that alignment (at least locate.min_matches stars; with few stars
        the scale is rougher, so the count is kept). Only frames aligned on their stars are measured
        (not those placed from the comet's path or the sky); the reference is 1."""
        ref = al.ref
        out: dict[str, tuple[float, int]] = {ref: (1.0, int(self.st[ref]["count"]))}
        for p, m in al.star_m.items():
            if p == ref or not str(al.method.get(p, "")).startswith("stars") or not len(self.sxy[p]):
                continue
            m1, n1, _ = refine(self.sxy[p], self.sxy[ref], np.asarray(m, np.float64), self.tol, self.mm,
                               allow_rotation=True)
            if m1 is not None:
                out[p] = (_stars.scale_of(m1), int(n1))
        return out

    # ----------------------------------------------------------------- 4/5. brightness, transforms, weights

    def brightness(self, ref: str) -> dict:
        """Each frame's scale to the reference from the coma in a ring outside every frame's
        saturated core (exposure time, cloud, haze), and its noise after scaling."""
        res, good = self.res, self.good
        rsat = np.array([res[p]["comet"]["r_sat"] for p in good])
        rhalf = np.array([res[p]["comet"]["r_half"] for p in good])
        rcoma = np.array([res[p]["comet"]["r_coma"] for p in good])
        r_in = float(max(1.5 * np.percentile(rsat, 90), 2.0 * np.median(rhalf), 3.0))
        r_out = float(min(max(2.0 * r_in, r_in + 6), max(np.median(rcoma), r_in + 4)))
        ring = {}
        for p in good:
            pr = np.asarray(res[p]["profile"], np.float64)
            seg = pr[int(r_in):int(math.ceil(r_out))]
            seg = seg[np.isfinite(seg)]
            ring[p] = float(np.mean(seg)) if seg.size >= 2 and res[p]["comet"]["r_sat"] < r_in else float("nan")
        exp = {p: _f(self.meta[p]["exposure_s"], 1.0) for p in good}
        s_ref = ring[ref]
        k = {}
        for p in good:
            if math.isfinite(ring[p]) and ring[p] > 0 and math.isfinite(s_ref) and s_ref > 0:
                k[p] = s_ref / ring[p]
        trans = [k[p] * exp[p] / exp[ref] for p in k]
        t_med = float(np.median(trans)) if trans else 1.0
        for p in good:
            if p not in k:
                k[p] = exp[ref] / exp[p] * t_med
                self.notes.append(f"{Path(p).name}: coma ring saturated or unmeasurable: brightness from the exposure time")
        nl = {p: float(np.mean(res[p]["noise8"])) * k[p] for p in good}
        return {"k": k, "exp": exp, "noise_norm": nl, "t_med": t_med, "ring_px": [2 * r_in, 2 * r_out],
                "comet": {"r_coma_px": float(2 * np.median(rcoma)), "r_sat_px_max": float(2 * rsat.max()),
                          "saturated_frames": int((rsat > 0).sum())}}

    def frame_list(self, al: Alignment, track, resid: dict, rot_fit, br: dict, comets: dict,
                   scales: dict | None = None) -> list[dict]:
        """Per frame: star and comet transforms at full resolution, brightness scale, weight, and
        (scales, from frame_scales) the frame's own scale against the reference."""
        res, meta, tmin, ls, ref = self.res, self.meta, self.tmin, self.ls, al.ref
        nuc_full = {p: 2 * self.nuc[p] + 0.5 for p in self.good}
        ref_full = nuc_full[ref]
        frames = []
        for p in self.order:
            wgt = 1.0 if self.ss["weights"] == "equal" else 1.0 / max(br["noise_norm"][p], 1e-9) ** 2
            ms = _dstack.to_full_res(np.asarray(al.star_m[p], np.float64)) if p in al.star_m else None
            if ms is not None:
                mc = ms.copy()
                if ls["align_on"] == "track" and track is not None:
                    cxp, cyp = track[0], track[1]
                    tgt = 2 * np.array([np.polyval(cxp, tmin[ref]), np.polyval(cyp, tmin[ref])]) + 0.5
                    cur = 2 * np.array([np.polyval(cxp, tmin[p]), np.polyval(cyp, tmin[p])]) + 0.5
                    mc[:, 2] += tgt - cur
                else:
                    mc[:, 2] += ref_full - _stars.apply(ms, nuc_full[p][None])[0]
            else:
                a = _rotation(float(np.polyval(rot_fit, tmin[p])) if rot_fit is not None else 0.0)
                mc = np.hstack([a, (ref_full - a @ nuc_full[p])[:, None]])
            c = res[p]["comet"]
            frames.append({
                "path": p, "group": meta[p]["group"], "time_min": round(tmin[p], 4), "timestamp": meta[p]["timestamp"],
                "exposure_s": br["exp"][p], "m_star": ms.tolist() if ms is not None else None, "m_comet": mc.tolist(),
                "method": al.method.get(p, "comet only"), "star_matches": al.nmatch.get(p, 0),
                "path_residual_px": resid.get(p), "k": br["k"][p], "bg": res[p]["bg"], "w": wgt,
                "noise_norm": br["noise_norm"][p], "noise": res[p]["noise"], "dark_k": res[p]["dark_k"],
                "comet": {"x": float(nuc_full[p][0]), "y": float(nuc_full[p][1]), "r_coma": 2 * c["r_coma"],
                          "r_bright": 2 * c["r_bright"], "r_sat": 2 * c["r_sat"], "r_half": 2 * c["r_half"],
                          "fwhm": 2 * c["fwhm"], "elong": c["elong"]},
                "stars": int(res[p]["stars"]["count"]), "stars_ok": bool(comets.get(p, {}).get("stars_ok", True)),
                "scale_to_reference": round(scales[p][0], 6) if scales and p in scales else None,
                "scale_stars": scales[p][1] if scales and p in scales else None,
                **({"trails": res[p]["trails"]} if "trails" in res[p] else {})})
        wsum = sum(f["w"] for f in frames)
        for f in frames:
            f["w"] = f["w"] / wsum * len(frames)
        return frames

    def motion(self, al: Alignment, track, have: list[str]) -> dict | None:
        """The comet's motion in the reference frame (full-res px per minute) at the reference time."""
        if track is None:
            return None
        cxp, cyp, use, deg = track
        t_ref = self.tmin[al.ref]
        dvx = float(np.polyval(np.polyder(cxp), t_ref)) * 2 if len(cxp) > 1 else 0.0
        dvy = float(np.polyval(np.polyder(cyp), t_ref)) * 2 if len(cyp) > 1 else 0.0
        return {"vx_px_min": dvx, "vy_px_min": dvy, "speed_px_min": math.hypot(dvx, dvy),
                "direction_deg": math.degrees(math.atan2(-dvy, dvx)) % 360,   # counter-clockwise from +x (right)
                "degree": deg, "span_min": float(np.ptp([self.tmin[p] for p in have])) if have else 0.0,
                "frames_on_stars": int(sum(1 for p in self.order if al.method.get(p, "").startswith("stars")
                                           or p == al.ref))}
