"""Stacking in bands of rows (so a large sensor fits in memory) gives exactly the whole-frame result."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import stack as S  # noqa: E402  (first: cometproc finds astrocore)
from astrocore import resources as R  # noqa: E402
from astrocore import stack as _dstack  # noqa: E402
from cometproc.config import DEFAULTS  # noqa: E402

H, W = 300, 420


def _fake_load(path, group, cal_dir, pattern, fr):
    """A made-up calibrated frame: stars on a sky, a few saturated pixels, a vignetted corner."""
    i = int(Path(path).stem.split("_")[1])
    rng = np.random.default_rng(i)
    mosaic = rng.normal(2000, 40, (H, W))
    yy, xx = np.mgrid[0:H, 0:W]
    for x, y in np.random.default_rng(99).uniform([10, 10], [W - 10, H - 10], (25, 2)):
        mosaic += 14000 * np.exp(-((xx - x - 1.3 * i) ** 2 + (yy - y + 0.7 * i) ** 2) / 4.0)
    mosaic = np.clip(mosaic, 0, 15000).astype(np.uint16)
    meta = {"black": [1024], "clip": 15000, "cfa": [[0, 1], [3, 2]]}
    img = mosaic.astype(np.float32) / 1000.0
    field = np.ones((H, W), bool)
    field[:12, :30] = False
    ex = S.exclusion(fr, (H, W))
    use = field & ~ex if ex is not None else field
    return mosaic, meta, img, field, use


def _frames(n=6):
    out = []
    for i in range(n):
        th = 0.002 * i
        m = [[np.cos(th), -np.sin(th), 1.3 * i + 0.37], [np.sin(th), np.cos(th), -0.7 * i + 0.21]]
        out.append({"path": f"/x/f_{i}.cr2", "group": "g", "time_min": float(i), "k": 1.0 + 0.01 * i,
                    "bg": [0.1] * 3, "w": 1.0 - 0.05 * i, "noise_norm": 0.01, "noise": [0.01] * 3,
                    "m_star": m, "m_comet": m, "excl_circles": [[W / 2 + 3 * i, H / 2, 25.0]], "bin": i // 3})
    return out


def _job(frames, interp, rows, pas, files=None, anim=True):
    return {"cal_dir": "/x", "shape": [H, W], "ref_bg": [0.1] * 3, "sat_level": 0.9, "interp": interp,
            "clip_sigma": 3.0, "min_clip_frames": 3, "patterns": {}, "transform": "m_star",
            "anim_scale": 0.25 if anim else None, "precision": "double", "pass": pas, "frames": frames,
            "rows": list(rows), **(files or {})}


@pytest.mark.parametrize("interp", ["lanczos", "cubic"])
def test_bands_equal_the_whole_frame(monkeypatch, tmp_path, interp):
    monkeypatch.setattr(S, "load_frame", _fake_load)
    frames = _frames()
    whole = S.accumulate(_job(frames, interp, (0, H), 1))
    files = {}
    for k in ("sw", "swx", "swx2"):
        files[f"{k}_file"] = str(tmp_path / f"{k}.npy")
        np.save(files[f"{k}_file"], whole[k])
    files["n_file"] = str(tmp_path / "n.npy")
    np.save(files["n_file"], whole["ncount"])
    whole2 = S.accumulate(_job(frames, interp, (0, H), 2, files, anim=False))
    bands = _dstack.band_rows(H, 4)
    assert len(bands) == 4 and bands[0][0] == 0 and bands[-1][1] == H
    for bi, (y0, y1) in enumerate(bands):
        part = S.accumulate(_job(frames, interp, (y0, y1), 1, anim=bi == 0))
        for k in ("sw", "swx", "swx2", "swsat", "swcov", "swex", "ncount"):
            assert np.array_equal(part[k], whole[k][y0:y1]), (k, y0)
        if bi == 0:
            assert set(part["anim"]) == set(whole["anim"])
            for b in whole["anim"]:
                assert all(np.array_equal(u, v) for u, v in zip(part["anim"][b], whole["anim"][b], strict=True))
        else:
            assert "anim" not in part
        bf = {}
        for k in ("sw", "swx", "swx2"):
            bf[f"{k}_file"] = str(tmp_path / f"b{bi}_{k}.npy")
            np.save(bf[f"{k}_file"], part[k])
        bf["n_file"] = str(tmp_path / f"b{bi}_n.npy")
        np.save(bf["n_file"], part["ncount"])
        p2 = S.accumulate(_job(frames, interp, (y0, y1), 2, bf, anim=False))
        for k in ("sw", "swx", "nrej"):
            assert np.array_equal(p2[k], whole2[k][y0:y1]), (k, y0)
    assert whole["swex"].any() and whole["swsat"].any()          # exclusions and saturation were exercised


def test_plan_with_cometproc_memory():
    """cometproc's measured memory with the shared planner: a 61-megapixel camera in 16 GB needs bands."""
    for prec in ("double", "single"):
        model = S.STACK_MEMORY[prec]
        assert set(model) == {"worker_fixed", "worker_band", "parent_loop_fixed", "parent_loop_band",
                              "parent_pictures"}
        assert R.plan_bands("auto", 18_000_000, model, 16e9) == 1
        b = R.plan_bands("auto", 61_000_000, model, 16e9)
        assert 1 < b < R.MAX_BANDS and sum(R.band_memory(61_000_000, b, model)) <= 0.85 * 16e9
    assert DEFAULTS["stack"]["bands"] == "auto"


def test_animation_keeps_bright_weighted_means_finite(tmp_path):
    """Animation storage must preserve calibrated values above float16's limit."""
    sdir = tmp_path / "stars"
    sdir.mkdir()
    values = np.full((3, 4, 3), 70_000, dtype=np.float32)
    weights = np.ones((3, 4), dtype=np.float32)
    frame = {"time_min": 1.0, "path": "synthetic.fit", "m_star": np.eye(3),
             "comet": {"x": 1.0, "y": 1.0}}
    results = {"comet": {}, "stars": {"anim": {0: (values, weights)}}}

    S._stack_records(1, [], {}, None, results, sdir, [frame], {"animation_scale": 0.25})

    with np.load(sdir / "animation" / "frames.npz") as frames:
        image = frames["f000"]
    assert image.dtype == np.float32
    assert np.isfinite(image).all()
    assert np.array_equal(image, values)
