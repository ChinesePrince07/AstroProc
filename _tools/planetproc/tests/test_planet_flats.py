"""planetproc uses flats (astrocore.lucky.calib): a flat video of the capture's
session, same camera and frame size, is found by the scan, built into a master and divided into
every frame; the report says so. A dust shadow fixed on the sensor is taken out of the stack."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import catalog, cli, config  # noqa: E402

H, W, R = 128, 160, 26
SETTINGS = ("[ZWO ASI224MC]\nFrameType={ft}\nColour Space=MONO8\nGain=300\nExposure={e}ms\n"
            "StartCapture={s}\nFrameCount={n}\n")


def _dust():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # a dust shadow on the sensor, right where the planet sits (tracking was good)
    return (1 - 0.35 * (np.hypot(xx - W / 2 - 6, yy - H / 2 + 4) < 6)).astype(np.float32)


def _library(root: Path, with_flat: bool):
    from astrocore.lucky import sources
    rng = np.random.default_rng(3)
    dust = _dust()
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def frame():
        cx, cy = W / 2 + rng.normal(0, 0.3), H / 2 + rng.normal(0, 0.3)
        disc = np.where(np.hypot(xx - cx, yy - cy) < R, 0.8, 0.0) * (0.9 + 0.1 * np.sin((yy - cy) / 4))
        return np.clip((disc * dust * 230 + 4 + rng.normal(0, 1.0, disc.shape)), 0, 255).astype(np.uint8)
    day = root / "Jupiter" / "2026-01-10"
    sources.write_ser(day / "cap.ser", (frame() for _ in range(60)), instrument="ZWO ASI224MC")
    (day / "cap.CameraSettings.txt").write_text(SETTINGS.format(ft="Light", e="5.0", s="2026-01-10T03:00:00Z", n=60))
    if with_flat:
        fl = day / "flats"
        sources.write_ser(fl / "flat.ser", (np.clip(dust * 160 + 4 + rng.normal(0, 1.0, dust.shape), 0, 255)
                                            .astype(np.uint8) for _ in range(20)), instrument="ZWO ASI224MC")
        (fl / "flat.CameraSettings.txt").write_text(SETTINGS.format(ft="Flat", e="1.0", s="2026-01-10T03:10:00Z", n=20))


def _run(root: Path) -> dict:
    assert cli.main(["run", "--root", str(root)]) == 0
    rep = next((root / "_processed" / "Jupiter").rglob("report.json"))
    return json.loads(rep.read_text(encoding="utf-8")), rep.parent


def test_scan_finds_the_flat(tmp_path):
    _library(tmp_path, True)
    cfg = config.load_config(None, {"general": {"root": str(tmp_path)}})
    cat = catalog.scan(cfg, log=lambda *a, **k: None)
    assert [c["id"] for c in cat["captures"]] == ["Jupiter/2026-01-10/cap"]
    assert cat["captures"][0]["planet"] == "Jupiter"
    assert [c["cal_type"] for c in cat["calibration"]] == ["flat"]


def test_the_flat_is_used_and_takes_the_dust_out(tmp_path):
    import cv2
    _library(tmp_path / "a", True)
    _library(tmp_path / "b", False)
    rep_a, out_a = _run(tmp_path / "a")
    rep_b, out_b = _run(tmp_path / "b")
    assert rep_a.get("flat", {}).get("same_session") is True, rep_a.get("flat")
    assert "flat" not in rep_b
    # the dust shadow's depth in the linear stack, against the disc around it
    def depth(folder):
        im = cv2.imread(str(folder / "stack_linear.tif"), cv2.IMREAD_UNCHANGED).astype(np.float32)
        im = im.mean(axis=2) if im.ndim == 3 else im
        yy, xx = np.mgrid[0:im.shape[0], 0:im.shape[1]]
        on = im > 0.3 * np.percentile(im, 99.5)           # the disc: its centre is the centroid
        cy, cx = yy[on].mean(), xx[on].mean()
        spot = np.hypot(xx - cx - 6, yy - cy + 4) < 3
        ring = (np.hypot(xx - cx - 6, yy - cy + 4) > 8) & (np.hypot(xx - cx, yy - cy) < R - 6)
        return 1 - im[spot].mean() / im[ring].mean()
    with_flat, without = depth(out_a), depth(out_b)
    assert without > 0.25, without                   # the 35 % shadow, against the banded disc
    assert with_flat < without / 3, (with_flat, without)   # what's left is the disc's own bands


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
