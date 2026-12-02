"""Stage 5 for a lunar eclipse: timelapse videos.

Uses the HDR moments of stage 3 and the clock and camera angle of stage 4.
The Moon is held still in the middle, always the same size and turned
zenith-up at mid-eclipse (`timelapse.orientation`), while Earth's shadow moves
across it.

  stepping   every moment (bracket) in turn: shown for `step_hold_frames`,
             dissolving into the next over `step_dissolve_frames`.
  smooth     an even clock from the first moment to the last
             (`partial_seconds` + `totality_seconds` of video): each moment is held
             around its own time and dissolves into the next over
             `lunar_dissolve` of the gap between them (blending two photos taken
             minutes apart would show the shadow's edge twice).

Each moment is its own HDR picture (`composite.lunar_brightness` "each": the
Moon stays visible through totality) or all share one scale ("true").
Overlay: local time and the phase (penumbral, partial with how much of the Moon
is in the umbra, totality with its running time).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import cv2
import numpy as np

from astrocore import sunmoon as ephem
from .composite import _cam_time, display_matrix, local_time
from astrocore.events import Reporter
from .lunar import load_store, moment_levels, tone
from .sessions import resolve_composite, resolve_lunar
from .timelapse import VideoSink, _overlay


def lunar_phase_text(t_utc, ecl: dict) -> str:
    sh = ephem.shadow(t_utc)
    f = ephem.umbra_fraction(sh["sep"], sh["r_umbra"], sh["sd_moon"])
    if ecl.get("U2") and ecl.get("U3") and ecl["U2"] <= t_utc <= ecl["U3"]:
        s = (t_utc - ecl["U2"]).total_seconds()
        tot = (ecl["U3"] - ecl["U2"]).total_seconds()
        return f"Totality  {int(s // 3600)}:{int(s % 3600 // 60):02d} of {int(tot // 3600)}:{int(tot % 3600 // 60):02d}"
    if f > 0:
        return f"Partial eclipse  {f * 100:.0f}% in Earth's umbra"
    if sh["sep"] < sh["r_penumbra"] + sh["sd_moon"]:
        return "Penumbral eclipse"
    return ""


def run_lunar_timelapse(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    rep = reporter or Reporter("eclipseproc")
    ts, cs, gen, ls = settings["timelapse"], settings["composite"], settings["general"], settings["lunar"]
    out = session_out / "timelapse"
    out.mkdir(parents=True, exist_ok=True)
    ldir, cdir = resolve_lunar(session_out), resolve_composite(session_out)
    if ldir is None:
        rep.error("timelapse: no lunar (HDR Moon) results; run the hdr stage first")
        return {"status": "error"}
    lrep = json.loads((ldir / "report.json").read_text(encoding="utf-8"))
    comp = json.loads((cdir / "report.json").read_text(encoding="utf-8")) if cdir else {}
    summ = json.loads((session_out / "summary.json").read_text(encoding="utf-8"))
    ecl = {k: dt.datetime.fromisoformat(v) for k, v in (summ.get("lunar_eclipse") or {}).items()
           if isinstance(v, str) and v[:2] in ("19", "20")}
    clock = comp.get("clock") or {}
    offset = dt.timedelta(seconds=clock["camera_minus_utc_s"]) if clock.get("camera_minus_utc_s") is not None else None
    tz_h = clock.get("assumed_zone_hours", 0)
    cam = None
    if comp.get("camera_angle"):
        cam = dict(comp["camera_angle"])
        cam["t0"] = dt.datetime.fromisoformat(cam["t0"])
    site = None
    if gen.get("site_lat") is not None and gen.get("site_lon") is not None:
        site = {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0)}
    # one setup (the composite's), every moment
    main = comp.get("setup_used")
    moms = [m for m in lrep["moments"] if main is None or m["setup"] == main]
    if len(moms) < 2:
        rep.warning("timelapse: fewer than 2 moments; nothing to animate")
        return {"status": "nothing"}
    for m in moms:
        m["_cam"] = _cam_time(m["cam_time"])
        m["t_utc"] = (m["_cam"] - offset).replace(tzinfo=dt.timezone.utc) if offset is not None else None
        m["store"] = str(ldir / "moments" / Path(m["store"]).name)
    moms.sort(key=lambda m: m["_cam"])

    W, H, fps = int(ts["width"]), int(ts["height"]), int(ts["fps"])
    r_out = float(ts["sun_radius"]) * H
    mode = ts["orientation"] if cam else "camera"
    t_mid = ecl.get("max") or (moms[len(moms) // 2]["t_utc"])
    q_fix = ephem.moon_sky(t_mid, site["lat"], site["lon"], site["h"])["parallactic_deg"] if (site and t_mid) else 0.0
    wb = np.array(lrep["white_balance"], np.float32)
    true_scale = cs.get("lunar_brightness", "each") == "true"

    # every moment as a video-sized, oriented, tone-mapped tile (the Moon centred)
    tiles = []
    zs = [load_store(m["store"]) for m in moms]
    if true_scale:
        lev = [moment_levels(z["rad"] * wb, z["centre"], z["r"]) for z in zs]
        g_hi, g_lo = max(h for h, _ in lev), min(lo for _, lo in lev)
    for m, z in zip(moms, zs, strict=True):
        img = tone(z["rad"], z["centre"], z["r"], wb, float(ls["shadow_level"]), float(ls["saturation"]),
                   **({"hi": g_hi, "lo": g_lo} if true_scale else {}))
        if mode == "zenith-fixed":
            mat = display_matrix(cam, m["t_utc"], "zenith", q_fix)
        elif mode in ("zenith", "north"):
            q = ephem.moon_sky(m["t_utc"], site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
            mat = display_matrix(cam, m["t_utc"], mode, q)
        else:
            mat = np.eye(2)
        m["_mat"] = mat
        a = mat * (r_out / z["r"])
        t = np.array([W / 2, H / 2]) - a @ np.array(z["centre"], np.float64)
        tile = cv2.warpAffine(img, np.hstack([a, t[:, None]]).astype(np.float32), (W, H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT)
        tiles.append((np.clip(tile, 0, 1) * 255 + 0.5).astype(np.uint8))       # (memory: 6 MB a tile)

    def info_at(t_utc, cam_t):
        if t_utc is None:
            return {"time": cam_t.strftime("%H:%M:%S") + " (camera)", "phase": ""}
        return {"time": local_time(t_utc, gen, tz_h).strftime("%H:%M:%S"), "phase": lunar_phase_text(t_utc, ecl)}

    def frame8(rgb):
        return (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)[..., ::-1].copy()

    files, timeline, videos = [], {}, {}
    for version in ts["versions"]:
        entries = []
        if version == "stepping":
            diss = int(ts["step_dissolve_frames"])
            # few moments: each held longer, so the video lasts about 12 s (at most 1 s a moment)
            hold = max(int(ts["step_hold_frames"]), min(fps, int(12 * fps / len(moms)) - diss))
            for i, m in enumerate(moms):
                for _ in range(max(hold, 1)):
                    entries.append((i, i, 0.0, m["t_utc"], m["_cam"]))
                if i + 1 < len(moms):
                    for k in range(diss):
                        w = (k + 1) / (diss + 1)
                        tu = None if m["t_utc"] is None else m["t_utc"] + (moms[i + 1]["t_utc"] - m["t_utc"]) * w
                        tc = m["_cam"] + (moms[i + 1]["_cam"] - m["_cam"]) * w
                        entries.append((i, i + 1, w, tu, tc))
        else:
            n = max(2, int(round((float(ts["partial_seconds"]) + float(ts["totality_seconds"])) * fps)))
            c0, c1 = moms[0]["_cam"], moms[-1]["_cam"]
            cams = [m["_cam"] for m in moms]
            for k in range(n):
                tc = c0 + (c1 - c0) * (k / (n - 1))
                b = next((j for j, c in enumerate(cams) if c >= tc), len(cams) - 1)
                a_ = max(b - 1, 0)
                span = (cams[b] - cams[a_]).total_seconds()
                w = 0.0 if span <= 0 else min(max((tc - cams[a_]).total_seconds() / span, 0.0), 1.0)
                tu = None if offset is None else (tc - offset).replace(tzinfo=dt.timezone.utc)
                entries.append((a_, b, w, tu, tc))
        mp4 = out / f"lunar_timelapse_{version}.mp4" if ts["mp4"] else None
        gif = out / f"lunar_timelapse_{version}.gif" if ts["gif"] else None
        sink = VideoSink(mp4, (W, H), fps, gif, int(ts["gif_width"]), int(ts["gif_fps"]),
                         out / f"frames_{version}" if ts["frame_images"] else None)
        tl = []
        for k, (a_, b, w, tu, tc) in enumerate(entries):
            if version == "smooth":
                # each photo held, a quick dissolve around the midpoint to the next: blending
                # two photos far apart in time would show the shadow's edge twice
                w = float(np.clip((w - 0.5) / float(ts["lunar_dissolve"]) + 0.5, 0, 1))
                w = w * w * (3 - 2 * w)
            if w <= 0 or a_ == b:
                rgb = tiles[a_].astype(np.float32) / 255
            elif w >= 1:
                rgb = tiles[b].astype(np.float32) / 255
            else:
                rgb = ((1 - w) * tiles[a_].astype(np.float32) + w * tiles[b].astype(np.float32)) / 255
            inf = info_at(tu, tc)
            img8 = _overlay(frame8(rgb), inf, ts["overlay"], H)
            sink.write(img8)
            tl.append({"frame": k, "moments": [moms[a_]["idx"], moms[b]["idx"]], "w": round(w, 3),
                       "t": tu.isoformat(timespec="seconds") if tu else None, "camera_time": tc.isoformat(timespec="seconds"),
                       "text": inf})
            if k % 50 == 0:
                rep.progress(k + 1, len(entries), f"writing {version} video", every_s=2)
        files += ([str(mp4)] if mp4 else []) + sink.close()
        timeline[version] = tl
        videos[version] = {"frames": len(entries), "seconds": round(len(entries) / fps, 1), "codec": sink.codec}
        rep.info(f"{version}: {len(entries)} frames ({len(entries) / fps:.1f} s)")
    (out / "timeline.json").write_text(json.dumps(timeline, indent=1), encoding="utf-8")
    report = {"status": "ok", "kind": "lunar", "videos": videos, "files": files, "moments": len(moms),
              "orientation": mode, "size": [W, H], "fps": fps}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
