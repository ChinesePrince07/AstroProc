"""astrocore.calcheck: dust and flats against the lights."""
import csv
import json

import numpy as np

from astrocore import calcheck as C
from astrocore.lucky import flats as LF


def _vignetted(h, w, dust=(), noise=0.002, seed=1):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:h, :w]
    rr = np.hypot(xx - w / 2, yy - h / 2) / (np.hypot(w, h) / 2)
    f = np.cos(np.clip(rr * 0.9, 0, 1.4)) ** 4
    for x, y, r, depth in dust:
        f = f * (1 - depth * (np.hypot(xx - x, yy - y) < r))
    return (f + rng.normal(0, noise, (h, w))).astype(np.float32)


def test_where_names_the_ninths():
    assert C.where(0.1, 0.1) == "top-left"
    assert C.where(0.5, 0.5) == "centre"
    assert C.where(0.9, 0.5) == "middle-right"
    assert C.where(0.5, 0.9) == "bottom-centre"
    assert C.places([{"where": "top-left"}, {"where": "centre"}, {"where": "top-left"}]) == "top-left (2), centre"


def test_spots_finds_a_shadow_and_a_bright_spot_where_they_are():
    rng = np.random.default_rng(2)
    h, w = 900, 1500
    yy, xx = np.mgrid[:h, :w]
    rel = rng.normal(0, 0.02, (h, w)).astype(np.float32)
    rel -= 0.03 * (np.hypot(xx - 200, yy - 150) < 25)
    rel += 0.025 * (np.hypot(xx - 1250, yy - 750) < 20)
    sp = C.spots(rel)
    assert len(sp["dark"]) == 1 and sp["dark"][0]["where"] == "top-left"
    assert abs(sp["dark"][0]["x"] - 200 / w) < 0.01 and abs(sp["dark"][0]["radius_px"] - 25) < 5
    assert len(sp["bright"]) == 1 and sp["bright"][0]["where"] == "bottom-right"
    clean = C.spots(rng.normal(0, 0.02, (h, w)).astype(np.float32))
    assert clean["dark"] == [] and clean["bright"] == []


def test_flat_check_clean_and_dusty_flats():
    clean = _vignetted(1000, 1500)
    f = C.flat_check(clean, flat_name="F", same_session=True, days=0)
    assert [x["kind"] for x in f] == ["flat_clean"]
    dusty = _vignetted(1000, 1500, dust=[(1300, 120, 18, 0.05)])
    f = C.flat_check(dusty, flat_name="F", same_session=True, days=0)
    assert f[0]["kind"] == "flat_dust" and f[0]["level"] == "info" and f[0]["spots"][0]["where"] == "top-right"
    f = C.flat_check(dusty, flat_name="F", flat_date="2024-01-01", lights_date="2024-03-01")
    assert f[0]["level"] == "warning" and "60 days" in f[0]["message"] and f[0]["items"]
    # a clean flat from long ago: only its age
    f = C.flat_check(clean, flat_name="F", flat_date="2024-01-01", lights_date="2024-03-01")
    assert [x["kind"] for x in f] == ["flat_clean", "flat_age"] and f[1]["level"] == "warning"


def test_flat_check_bayer_mosaic_and_unusable_field():
    flat = _vignetted(800, 1200, dust=[(300, 600, 16, 0.06)])
    flat[:, :60] = 1.0                       # the video flats' "unusable here" value
    f = C.flat_check(flat, bayer_mosaic=True, same_session=True, days=0, unusable=1.0)
    assert f[0]["kind"] == "flat_dust" and len(f[0]["spots"]) == 1 and f[0]["spots"][0]["where"] == "bottom-left"


def _row(flat="L1", score="0.0100", alts="L2 (0.0080); no flat (0.0300)", group="g"):
    return {"group": group, "flat": flat, "flat_score": score, "flat_alternatives": alts}


def test_plan_check():
    sets = {"L1": {"date": "2024-01-01", "source": "library"}, "L2": {"date": "2023-06-01", "source": "library"},
            "S": {"date": "2024-03-01", "source": "session"}}
    f = C.plan_check(_row(), sets, "2024-03-01")
    kinds = {x["kind"]: x for x in f}
    assert kinds["flat_age"]["level"] == "warning" and kinds["flat_age"]["days_from_lights"] == 60
    assert kinds["better_flat"]["better_flat"] == "L2" and "20 %" in kinds["better_flat"]["message"]
    f = C.plan_check(_row("S", "0.0100", "no flat (0.0090)"), sets, "2024-03-01")
    assert [x["kind"] for x in f] == ["flat_no_better_than_none"]
    f = C.plan_check(_row("none", "", ""), sets, "2024-03-01")
    assert f[0]["kind"] == "no_flat"
    # a near tie (within BETTER_FIT) is not mentioned; a flat a few days off is only info
    sets["L1"]["date"] = "2024-02-25"
    f = C.plan_check(_row(alts="L2 (0.0098)"), sets, "2024-03-01")
    assert [(x["kind"], x["level"]) for x in f] == [("flat_age", "info")]


def test_bright_mask_leaves_out_a_bright_core():
    h, w = 400, 600
    yy, xx = np.mgrid[:h, :w]
    stack = 10 + 40 * np.exp(-((xx - 300) ** 2 + (yy - 200) ** 2) / (2 * 15 ** 2))
    m = C.bright_mask(stack.astype(np.float32), None, 10.0, 8)
    assert m.shape == (200, 300) and m[100, 150] and not m[10, 10]


def test_stack_check_reads_the_plan_and_names_the_flat(tmp_path):
    with open(tmp_path / "calibration_plan.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["group", "flat", "flat_score", "flat_alternatives"])
        w.writeheader()
        w.writerow(_row())
    (tmp_path / "calibration_sets.json").write_text(json.dumps(
        {"sets": [{"id": "L1", "date": "2024-01-01", "source": "library"},
                  {"id": "L2", "date": "2023-06-01", "source": "library"}]}))
    (tmp_path / "summary.json").write_text(json.dumps({"night": "2024-03-01"}))
    h, w = 800, 1200
    yy, xx = np.mgrid[:h, :w]
    rng = np.random.default_rng(3)
    pat = rng.normal(0, 0.3, (h, w)) - 0.4 * (np.hypot(xx - 200, yy - 150) < 30)   # 4 % of a sky of 10 ADU
    frames = [{"bg": [10.0, 10.0, 10.0], "m": [[1, 0, dx], [0, 1, 0]]} for dx in (0, 20, 40)]
    msgs = []

    class Rep:
        def warning(self, m, items=None):
            msgs.append(("warning", m, items))

        def info(self, m):
            msgs.append(("info", m, None))
    f = C.stack_check(tmp_path, "g", pat.astype(np.float32), frames, tmp_path / "cc.jpg", {"used": True}, Rep())
    dust = [x for x in f if x["kind"] == "dust_uncovered"]
    assert dust and dust[0]["spots"][0]["where"] == "top-left"
    assert "flat L1, shot 60 days from the lights" in dust[0]["message"] and "L2 fits" in dust[0]["message"]
    assert (tmp_path / "cc.jpg").exists() and dust[0]["picture"]
    assert any(k == "warning" and "dust shadow" in m and items for k, m, items in msgs)
    # no pattern: said so, as information
    f = C.stack_check(tmp_path, "g", None, frames, None, {"used": False, "reason": "frames barely moved"})
    assert any(x["kind"] == "dust_not_checked" and "frames barely moved" in x["message"] for x in f)


def test_lucky_flat_check_from_a_match():
    flat = _vignetted(600, 800, dust=[(100, 100, 12, 0.06)])
    mt = {"flat": {"files": ["/x/flats/flat_0001.ser"]}, "same_session": False, "days": 12.0}
    f = LF.check(flat, mt, None)
    assert f[0]["kind"] == "flat_dust" and f[0]["level"] == "warning" and "flat_0001.ser" in f[0]["message"]
    mt["same_session"], mt["days"] = True, 0.1
    assert LF.check(flat, mt, None)[0]["level"] == "info"
