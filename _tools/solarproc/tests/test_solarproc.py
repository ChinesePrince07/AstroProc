"""solarproc's finish, settings and interface (quick; the end-to-end run is synthetic_check.py)."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import synthetic  # noqa: E402
from solarproc import finish as F  # noqa: E402
from solarproc.config import DEFAULTS, describe_settings, load_config  # noqa: E402


def _fc(**kw):
    fc = copy.deepcopy(DEFAULTS["finish"])
    fc.update(kw)
    return fc


def _stack(seed=0):
    import cv2
    t = synthetic.sun(260, 260, 130, 130, 100, seed=seed)
    return cv2.GaussianBlur(t, (0, 0), 1.5)


def _rings(img, cx, cy, r):
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    rho = np.hypot(xx - cx, yy - cy) / r
    return np.array([np.median(img[(rho > a) & (rho < a + 0.1)]) for a in np.arange(0, 0.95, 0.1)])


def test_limb_darkening_kept_or_flattened():
    s = _stack()
    keep, rep, geo = F.finish_stack(s, None, _fc(orientation="as-shot", contrast=0, sharpen="none"), r_hint=100)
    assert abs(rep["limb_darkening"]["a"] - 0.6) < 0.08
    c = keep.shape[0] / 2
    rk = _rings(keep, c, c, 100)
    assert rk[-1] / rk[0] < 0.75                          # darker towards the limb, as it looks
    flat, rep2, _ = F.finish_stack(s, None, _fc(flatten_limb=1.0, contrast=0, sharpen="none"), r_hint=100)
    rf = _rings(flat, flat.shape[0] / 2, flat.shape[0] / 2, 100)
    assert rf[-1] / rf[0] > 0.93 and rep2["limb_flattened"] == 1.0


def test_blur_measured_without_the_limb_darkening():
    s = _stack()
    _f, rep, _g = F.finish_stack(s, None, _fc(), r_hint=100)
    assert rep["blur"] == "measured at the limb" and 1.0 < rep["psf_sigma_px"] < 2.2, rep["psf_sigma_px"]


def test_crop_rotation_and_colour():
    s = _stack()
    a, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=100)
    assert a.ndim == 2 and abs(a.shape[0] - 220) <= 2 and rep["crop"]["size"] == a.shape[0]
    b, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=100, rotation_deg=30)
    assert abs(b.shape[0] - a.shape[0]) <= 2 and rep["rotation_deg"] == 30
    col = np.dstack([s * 0.9, s, s * 1.1])
    n, _r, _ = F.finish_stack(col, None, _fc(colour="neutral"), r_hint=100)
    y, _r, _ = F.finish_stack(col, None, _fc(colour="solar"), r_hint=100)
    k, _r, _ = F.finish_stack(col, None, _fc(colour="as-shot"), r_hint=100)
    assert n.ndim == 2 and y.ndim == 3 and k.ndim == 3
    assert y[..., 2].mean() > y[..., 0].mean() * 2
    assert k[..., 2].mean() > k[..., 0].mean()          # as shot: the red (1.1) stays above the blue (0.9)


def test_close_up_takes_an_assumed_blur():
    t = synthetic.sun(500, 500, 250, 250, 600, seed=3)[100:300, 100:300]
    f, rep, _ = F.finish_stack(t, None, _fc())
    assert rep["blur"].startswith("assumed") and f.shape == t.shape


def test_settings_and_their_checks():
    assert load_config()["general"]["eclipse_frames"] == "handoff"
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"colour": "pink"}})
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"flatten_limb": 2}})
    with pytest.raises(ValueError):
        load_config(overrides={"general": {"site_lat": 40.0}})
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"nope": 1}})
    d = {s["key"]: s for s in describe_settings()}
    assert all("help" in s for s in d.values()), [k for k, s in d.items() if "help" not in s]
    assert d["general.eclipse_frames"]["choices"] == ["handoff", "process"]


def test_info_without_heavy_imports():
    code = ("import sys, json; sys.argv=['solarproc','info']; from solarproc.cli import main; main(); "
            "bad=[m for m in ('numpy','cv2','scipy') if m in sys.modules]; sys.stderr.write(json.dumps(bad))")
    r = subprocess.run([sys.executable, "-c", code], cwd=HERE.parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert json.loads(r.stderr.strip().splitlines()[-1]) == []
    assert info["category"] == "solar" and info["stages"] == ["scan", "process"] and info["review_points"] == ["scan"]
    assert {"info", "init-config", "run", "list"} <= set(info["commands"])


def test_help_marks_for_astrogui():
    r = subprocess.run([sys.executable, "-m", "solarproc", "run", "--help"], cwd=HERE.parent, capture_output=True,
                       text=True)
    assert r.returncode == 0
    assert "(repeatable" in r.stdout and "DIR" in r.stdout and "{scan,process}" in r.stdout


def test_site_from_the_shared_site_file(tmp_path, monkeypatch):
    """No site in the settings: the shared site file gives it; the settings' own site still wins."""
    from astrocore import site as S
    from solarproc.config import site_of
    p = S.save({"latitude": 51.48, "longitude": 0.0, "elevation_m": 45}, tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert site_of(load_config(None)) == {"lat": 51.48, "lon": 0.0, "h": 45.0}
    own = load_config(None, {"general": {"site_lat": 32.78, "site_lon": -96.8}})
    assert site_of(own) == {"lat": 32.78, "lon": -96.8, "h": 0.0}
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "none.json"))
    assert site_of(load_config(None)) is None


def test_a_site_picked_for_the_run(tmp_path, monkeypatch):
    """--site-name: a saved site picked for the run wins over the lock; an unknown name says what there is."""
    import pytest
    from astrocore import site as S
    from solarproc.config import site_of
    p = S.save_all([{"name": "Home", "latitude": 51.48, "longitude": 0.0},
                    {"name": "Dark", "latitude": 54.2, "longitude": -2.1, "elevation_m": 300}], "Home",
                   tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert site_of(load_config(None))["lat"] == 51.48
    s = load_config(None, {"general": {"site_name": "dark"}})
    assert site_of(s) == {"lat": 54.2, "lon": -2.1, "h": 300.0}
    with pytest.raises(ValueError, match="no saved site named 'Nowhere'"):
        load_config(None, {"general": {"site_name": "Nowhere"}})


def test_list_on_an_empty_library_says_what_it_looks_for(tmp_path):
    """`list` warns, as `scan` does, instead of printing only its first line (#121)."""
    r = subprocess.run([sys.executable, "-m", "solarproc", "list", "--root", str(tmp_path), "--json"], cwd=HERE.parent,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1
    ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    warn = [e["message"] for e in ev if e["event"] == "message" and e.get("level") == "warning"]
    assert warn and "no Sun captures found" in warn[0], ev
    assert next(e for e in ev if e["event"] == "items")["items"] == []
