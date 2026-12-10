"""Quick checks of individual pieces (no raw files, no worker processes). Run:
    python tests/unit_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402
# never the user's own gear file: no setups (EXIF + the built-in camera list), like a fresh install
_os.environ["ASTRO_GEAR"] = _os.path.join(_tempfile.mkdtemp(prefix="dsp_gear_"), "no_astro_gear.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from deepskyproc import frames  # noqa: E402
from fake_cr3 import fake_cr3, fake_raf  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)


# LibRaw colour indices: 0 R, 1 G, 2 B (X-Trans uses 1 for every green)
XTRANS = ["GGRGGB", "GGBGGR", "BRGRBG", "GGBGGR", "GGRGGB", "RBGBRG"]
IDX = {"R": 0, "G": 1, "B": 2}


def xtrans_colors(h: int, w: int) -> np.ndarray:
    tile = np.array([[IDX[ch] for ch in row] for row in XTRANS], np.int8)
    return np.tile(tile, (h // 6 + 1, w // 6 + 1))[:h, :w]


def test_cfa() -> None:
    bayer = np.tile(np.array([[0, 1], [3, 2]], np.int8), (20, 20))
    check("is_bayer: RGGB layout", frames.is_bayer(bayer))
    check("is_bayer: X-Trans layout is not Bayer", not frames.is_bayer(xtrans_colors(36, 36)))

    h, w = 60, 90
    col = xtrans_colors(h, w)
    rng = np.random.default_rng(3)
    level = {0: 1200.0, 1: 2500.0, 2: 800.0}
    img = np.vectorize(level.get)(col).astype(np.float32) + rng.normal(0, 1, (h, w)).astype(np.float32)
    out, black, b = frames.bin_to_bayer(img, col, [512.0, 513.0, 514.0, 513.0])
    check("bin_to_bayer: 3x3 blocks", b == 3, f"b={b}")
    check("bin_to_bayer: 2/3 size", out.shape == (2 * h // 3, 2 * w // 3), str(out.shape))
    means = [out[0::2, 0::2].mean(), out[0::2, 1::2].mean(), out[1::2, 1::2].mean()]
    check("bin_to_bayer: colours land in R, G, B cells",
          abs(means[0] - 1200) < 2 and abs(means[1] - 2500) < 2 and abs(means[2] - 800) < 2,
          ", ".join(f"{m:.0f}" for m in means))
    check("bin_to_bayer: black levels per RGGB cell", black == [512.0, 513.0, 514.0, 513.0], str(black))
    # linear: binning (a - b) equals binning a minus binning b, so dark subtraction stays exact
    dark = rng.normal(600, 5, (h, w)).astype(np.float32)
    a1, _, _ = frames.bin_to_bayer(img - dark, col, [0.0])
    a2 = frames.bin_to_bayer(img, col, [0.0])[0] - frames.bin_to_bayer(dark, col, [0.0])[0]
    check("bin_to_bayer: linear", float(np.abs(a1 - a2).max()) < 1e-3)


def test_metadata() -> None:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "IMG_0001.CR3"
        p.write_bytes(fake_cr3("Canon EOS R6", (1, 30), 3200, "2025:03:14 23:41:07", (250, 1)))
        m = frames.read_exif_fallback(p)
        check("CR3 metadata", m.get("camera") == "Canon EOS R6" and m.get("iso") == 3200
              and abs(m.get("exposure_s", 0) - 1 / 30) < 1e-4 and m.get("focal_mm") == 250.0
              and str(m.get("timestamp", "")).startswith("2025-03-14T23:41:07"), str(m))
        p = Path(d) / "DSCF0001.RAF"
        p.write_bytes(fake_raf("X-T3", (30, 1), 800, "2024:11:02 21:05:33", (135, 1)))
        m = frames.read_exif_fallback(p)
        check("RAF metadata", m.get("camera") == "X-T3" and m.get("iso") == 800
              and m.get("exposure_s") == 30.0 and m.get("focal_mm") == 135.0
              and str(m.get("timestamp", "")).startswith("2024-11-02T21:05:33"), str(m))


def test_workers() -> None:
    from astrocore.resources import workers_for
    n = workers_for(1.2, 3)
    check("worker count in range", 1 <= n <= 3, str(n))


def test_folders() -> None:
    from deepskyproc import calib_library as CL
    from deepskyproc import sessions as S
    from deepskyproc.config import load_config
    gen = load_config()["general"]
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d) / "Photos"
        for rel in ["M42 - Orion/a.CR2", "Horsehead attempt/n1/a.CR2", "Backyard Milky Way/a.NEF",
                    "Moon/a.CR2", "Darks/iso800/a.CR2", "Calibration stuff/x/a.CR2", "Empty/readme.txt",
                    "Cameras/Test/Flats/a.CR2", "_processed/x.txt",
                    "Manual Processing/M42 - Orion/a.CR2", "Old/M42 - Orion/b.CR2"]:
            (lib / rel).parent.mkdir(parents=True, exist_ok=True)
            (lib / rel).write_bytes(b"x")
        cat = [str(p.relative_to(lib)) for p in S.find_targets(lib, gen)]
        check("catalogue mode: only catalogue-named targets, none in Manual Processing",
              sorted(cat) == sorted(["M42 - Orion", str(Path("Old/M42 - Orion"))]), str(cat))

        class _Cache:
            def get_many(self, files, progress=None):
                return {str(f): {} for f in files}
        said = []
        _, _, comb = S.resolve_sessions(lib, {"general": dict(gen, small_sets=True)}, _Cache(), warn=said.append)
        check("two target folders with one name: the top-level one is used, with a warning",
              [c.target for c in comb] == [lib / "M42 - Orion"] and len(said) == 1, f"{[str(c.target) for c in comb]} {said}")
        anyg = dict(gen, target_mode="any")
        got = [p.name for p in S.find_targets(lib, anyg)]
        check("any mode: every top-level folder with raw files", got == ["Backyard Milky Way", "Horsehead attempt",
                                                                         "M42 - Orion", "Old"], str(got))
        t = lib / "Horsehead attempt"
        check("any mode: a target folder given as root", S.is_target_root(t, anyg) and S.library_root(t, anyg) == lib)
        check("any mode: the library given as root", not S.is_target_root(lib, anyg) and S.library_root(lib, anyg) == lib)

        # calibration folders whose names don't say the kind: decided from the frames
        real = frames.read_mosaic
        levels = {"lit": 2000.0, "dim": 130.0}

        def fake(path):
            v = levels["lit" if "flatty" in str(path) else "dim"]
            return np.full((20, 20), v, np.float32), {"black": [128.0] * 4, "clip": 4095.0}
        frames.read_mosaic = fake
        try:
            ex = {"a": {"exposure_s": 1 / 50}, "b": {"exposure_s": 1 / 8000}, "c": {"exposure_s": 60.0}}
            k = [CL.kind_from_pixels([Path(n)], {str(Path(n)): ex[x]}) for n, x in
                 (("flatty/1", "a"), ("q/1", "b"), ("q/2", "c"))]
            check("calibration kind from pixels: flat, bias, dark", k == ["flat", "bias", "dark"], str(k))
        finally:
            frames.read_mosaic = real


def test_astrocore():
    """The building blocks live in astrocore; deepskyproc's old module names are the same modules."""
    import astrocore
    import deepskyproc
    from deepskyproc import config
    from deepskyproc import stack as old_stack
    from astrocore import stack as new_stack
    check("deepskyproc.stack is astrocore.stack", old_stack is new_stack)
    check("deepskyproc.frames is astrocore.frames", frames is __import__("astrocore.frames").frames)
    check("settings unchanged", config.DEFAULTS == astrocore.defaults.DEFAULTS
          and config.DEFAULTS is not astrocore.defaults.DEFAULTS)
    d = config.describe_settings()
    check("every setting has help (the Settings tab's About column, #120)", all(x.get("help") for x in d),
          f"without: {[x['key'] for x in d if not x.get('help')]}")
    check("choices for fixed values", any(x["key"] == "general.target_mode" and x.get("choices") for x in d))
    config.RETIRED_SEEN.clear()                 # #148: outputs.jpeg was never read; older files still load
    cfg = config.load_config(None, {"stack": {"outputs": {"jpeg": False, "fits": False}},
                                    "integrate": {"outputs": {"jpeg": True}}})
    check("retired outputs.jpeg dropped with a note, the rest kept",
          "jpeg" not in cfg["stack"]["outputs"] and cfg["stack"]["outputs"]["fits"] is False
          and sorted(config.RETIRED_SEEN) == ["integrate.outputs.jpeg", "stack.outputs.jpeg"], str(config.RETIRED_SEEN))
    import re
    need = re.search(r'"astrocore>=([\d.]+)"', (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    have = tuple(int(x) for x in astrocore.__version__.split("."))
    check("versions: astrocore new enough", bool(re.fullmatch(r"\d+\.\d+\.\d+", deepskyproc.__version__))
          and need is not None and have >= tuple(int(x) for x in need.group(1).split(".")),
          f"deepskyproc {deepskyproc.__version__}, astrocore {astrocore.__version__}")


def _star_field(h, w, n, rng, flux=400.0, sigma=1.4):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w), np.float32)
    pos = np.column_stack([rng.uniform(20, w - 20, n), rng.uniform(20, h - 20, n)])
    for (x, y), f in zip(pos, rng.uniform(0.3, 1.0, n) * flux, strict=True):
        img += f * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sigma ** 2))
    return img, pos


def test_integrate_helpers():
    from deepskyproc import integrate
    rng = np.random.default_rng(3)
    h, w = 400, 600
    # colour vignetting: a sky that turns 2% redder towards the corners comes back even; green untouched
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / ((w / 2) ** 2 + (h / 2) ** 2)
    sky = np.stack([50 * (1 + 0.02 * r2), np.full((h, w), 100.0), np.full((h, w), 70.0)], -1).astype(np.float32)
    img = sky + rng.normal(0, 0.5, sky.shape).astype(np.float32)
    stars, _ = _star_field(h, w, 60, rng)
    img += stars[..., None]
    cover = np.ones((h, w), np.float32)
    out, info = integrate.colour_vignetting(img, cover)
    corner = (r2 > 0.8)
    centre = (r2 < 0.1)
    rg_c = float(np.median((out[..., 0] / out[..., 1])[corner])) / float(np.median((out[..., 0] / out[..., 1])[centre]))
    check("colour vignetting: corner tint removed", info["applied"] and abs(rg_c - 1) < 0.004,
          f"corner/centre red/green {rg_c:.4f}, {info}")
    check("colour vignetting: green untouched", np.array_equal(out[..., 1], img[..., 1]))
    flat = sky.copy()
    flat[..., 0] = 50
    out2, info2 = integrate.colour_vignetting(flat + rng.normal(0, 0.5, sky.shape).astype(np.float32), cover)
    check("colour vignetting: an even sky is left alone", not info2["applied"], str(info2))
    # a stack usable over only a third of its field still finds its stars
    lum, pos = _star_field(h, w, 40, rng)
    cov = np.zeros((h, w), np.float32)
    cov[:, : w // 3] = 1
    img3 = np.repeat((lum + 20 + rng.normal(0, 1.0, (h, w)).astype(np.float32))[..., None] * cov[..., None], 3, -1)
    st, _ = integrate._detect(np.repeat(np.repeat(img3, 2, 0), 2, 1), np.zeros((2 * h, 2 * w), bool),
                              np.repeat(np.repeat(cov, 2, 0), 2, 1) > 0.5)
    inside = int((pos[:, 0] < w / 3 - 25).sum())
    check("star detection on a partly covered stack", st["count"] >= 0.6 * inside, f"{st['count']} of ~{inside}")
    # same-night confirmation: 5 matches accepted only when a stack of that night agrees
    ref = {"x": pos[:, 0], "y": pos[:, 1], "count": len(pos), "flux": np.ones(len(pos))}
    th = np.radians(12.0)
    # 7 stars in common (one corner of the reference field: too few for the usual 8), the rest
    # of the stack's stars lie outside the reference field
    near = np.argsort(np.hypot(pos[:, 0] - 100, pos[:, 1] - 100))[:7]
    sel = pos[near]
    inv = np.linalg.inv(np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]))
    src_xy = (inv @ (sel - np.array([30, -10])).T).T          # src -> ref: rotate 12 deg, shift
    src_xy = np.vstack([src_xy, np.column_stack([rng.uniform(900, 1300, 10), rng.uniform(900, 1200, 10)])])
    src = {"x": src_xy[:, 0], "y": src_xy[:, 1], "count": len(src_xy), "flux": np.ones(len(src_xy))}
    from astrocore import stars as _st
    check("(the usual match fails on 7 stars)", not _st.match(src, ref, tol_px=1.5, min_matches=8,
                                                               scale_range=(0.2, 5.0))["ok"])
    e = {"night": "2022-02-10"}
    good = integrate._same_night_match(src, ref, e, [{"night": "2022-02-10", "group": "g", "rotation_deg": 12.1,
                                                      "scale": 1.0}])
    bad = integrate._same_night_match(src, ref, e, [{"night": "2022-02-10", "group": "g", "rotation_deg": 40.0,
                                                     "scale": 1.0}])
    other = integrate._same_night_match(src, ref, e, [{"night": "2022-02-11", "group": "g", "rotation_deg": 12.0,
                                                       "scale": 1.0}])
    check("short stack aligned when its night agrees", good["ok"] and abs(good["rotation"] - 12.0) < 0.2,
          f"{good.get('note') or good.get('reason')}")
    check("...and not when it doesn't", not bad["ok"] and not other["ok"])


if __name__ == "__main__":
    test_integrate_helpers()
    test_astrocore()
    test_folders()
    test_cfa()
    test_metadata()
    test_workers()
    print(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)
