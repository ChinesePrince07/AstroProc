"""Plate-solve helpers: the TAN projection, ASTAP's result files, and a stand-in ASTAP
(a Python script, started as a program on every system: astrocore.standin)."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import platesolve as ps  # noqa: E402
from astrocore.standin import make_program  # noqa: E402

S = 1.0 / 3600  # 1"/px in degrees


def _wcs(mirror=False, rot_deg=0.0, dec=40.0):
    th = math.radians(rot_deg)
    r = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    base = np.array([[S if mirror else -S, 0], [0, -S]])
    return ps.WCS(150.0, dec, 1001, 801, base @ r)


def test_roundtrip_and_scale():
    w = _wcs(rot_deg=23)
    xy = np.array([[0, 0], [1999, 1599], [1000, 800], [37.5, 1200.25]])
    back = w.world2pix(w.pix2world(xy))
    assert np.allclose(back, xy, atol=1e-6)
    assert w.scale_arcsec == pytest.approx(1.0, rel=1e-9)
    assert np.allclose(w.pix2world([1000, 800])[0], [150.0, 40.0])


def test_scaled_half_to_full():
    w = _wcs(rot_deg=10)
    f = w.scaled(2.0, 0.5)
    half = np.array([[100.0, 200.0], [1500.0, 30.0]])
    assert np.allclose(f.pix2world(2 * half + 0.5), w.pix2world(half), atol=1e-9)
    assert f.scale_arcsec == pytest.approx(0.5)


def test_keys_cd_and_cdelt():
    k = {"CRVAL1": "150", "CRVAL2": "40", "CRPIX1": "1001", "CRPIX2": "801",
         "CDELT1": str(-S), "CDELT2": str(-S), "CROTA2": "0"}
    w = ps.wcs_from_keys(k)
    assert w is not None and not w.mirrored and w.scale_arcsec == pytest.approx(1.0)
    assert ps.wcs_from_keys({"CRVAL1": "1"}) is None


def test_read_ini(tmp_path):
    p = tmp_path / "a.ini"
    p.write_text("PLTSOLVD=T\nCRVAL1=150.0\nCRVAL2= 40.0\ncd1_1=-2.7E-4\nERROR=\n")
    k = ps.read_ini(p)
    assert k["PLTSOLVD"] == "T" and k["CD1_1"] == "-2.7E-4" and k["CRVAL2"] == "40.0"


FAKE = r'''
import sys
a = sys.argv[1:]
o = a[a.index("-o") + 1]
args = open(o + ".args", "w"); args.write(" ".join(a)); args.close()
ok = "{ok}" == "1"
with open(o + ".ini", "w") as fh:
    if ok:
        fh.write("PLTSOLVD=T\nCRVAL1=150.0\nCRVAL2=40.0\nCRPIX1=501\nCRPIX2=401\n"
                 "CD1_1=-0.000555555\nCD1_2=0\nCD2_1=0\nCD2_2=-0.000555555\n")
    else:
        fh.write("PLTSOLVD=F\nERROR=Not enough stars.\n")
sys.exit(0 if ok else 2)
'''


def _fake(tmp_path, ok):
    return make_program(tmp_path / f"astap_{ok}", FAKE.format(ok=ok))


def test_solve_with_stand_in(tmp_path):
    img = np.random.default_rng(1).normal(100, 5, (800, 1000)).astype(np.float32)
    w, msg = ps.solve(_fake(tmp_path, 1), img, "ref", tmp_path / "w", scale_half=2.0, ra_deg=150, dec_deg=40,
                      radius_deg=10)
    assert msg == "solved" and w is not None
    assert w.scale_arcsec == pytest.approx(2.0, rel=1e-3)
    args = (tmp_path / "w" / "ref.args").read_text().split()
    assert args[args.index("-ra") + 1] == "10.00000"           # hours
    assert args[args.index("-spd") + 1] == "130.00000"         # Dec + 90
    assert float(args[args.index("-fov") + 1]) == pytest.approx(800 * 2.0 / 3600, abs=1e-3)
    assert not (tmp_path / "w" / "ref.fits").exists()          # removed after a solve
    w2, msg2 = ps.solve(_fake(tmp_path, 0), img, "ref2", tmp_path / "w")
    assert w2 is None and "Not enough stars" in msg2
    args = (tmp_path / "w" / "ref2.args").read_text().split()
    assert args[args.index("-r") + 1] == "180"                  # blind without a position


def test_find_astap(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "CANDIDATES", [])
    monkeypatch.setattr(ps.shutil, "which", lambda n: None)
    assert ps.find_astap({}, tmp_path) is None
    d = tmp_path / "_tools" / "astap"
    d.mkdir(parents=True)
    (d / "astap_cli").write_text("")
    assert ps.find_astap({}, tmp_path) == str(d / "astap_cli")
    assert ps.find_astap({"platesolve": {"astap_path": str(tmp_path / "nope")}}, tmp_path) is None
