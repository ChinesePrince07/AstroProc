"""astroplan frame: the fields and mosaic panels on the tangent plane, the camera angle, the readouts, the
pictures over a stand-in sky image, the cache and offline, the command line and the serve op."""
import csv
import datetime as dt
import io
import json
import math
import urllib.parse

import pytest
from PIL import Image, ImageDraw

from astroplan import framing as F
from astroplan import gear as G
from astroplan import targets as T
from astroplan.config import load_config


def sky_stand_in(calls=None):
    """A stand-in hips2fits: an image of the requested size, red near the top (north), blue near the
    left (east), so orientation can be checked."""
    def fetch(url, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if calls is not None:
            calls.append(q)
        n = int(q["width"])
        img = Image.new("RGB", (n, n), (20, 25, 40))
        d = ImageDraw.Draw(img)
        r = n // 30
        d.ellipse([n / 2 - r, n * 0.3 - r, n / 2 + r, n * 0.3 + r], fill=(255, 0, 0))     # north of centre
        d.ellipse([n * 0.3 - r, n / 2 - r, n * 0.3 + r, n / 2 + r], fill=(0, 0, 255))     # east of centre
        b = io.BytesIO()
        img.save(b, "JPEG", quality=95)
        return b.getvalue()
    return fetch


def _settings(**frame):
    s = load_config(None, {"site": {"latitude": 51.48, "longitude": 0.0, "timezone": "UTC"}})
    s["frame"].update(frame)
    return s


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, t):
        self.msgs.append(("info", t))

    def warning(self, t):
        self.msgs.append(("warning", t))

    error = warning

    def say(self, t=""):
        pass


def test_rotation_and_panels():
    s = G.Setup("t", "c", 1000, 4.0, (20.0, 10.0))
    hw, hh = F.half_field(s)
    p0 = F.panels(s, 0, 1, 1, 0)[0]
    (x0, y0), (x1, y1) = p0["corners"][0], p0["corners"][1]          # the top edge
    assert y0 == pytest.approx(hh) and y1 == pytest.approx(hh)
    assert x0 == pytest.approx(hw) and x1 == pytest.approx(-hw)      # frame's left is east at angle 0
    p90 = F.panels(s, 90, 1, 1, 0)[0]
    top_mid = [(a + b) / 2 for a, b in zip(p90["corners"][0], p90["corners"][1], strict=True)]
    assert top_mid[0] == pytest.approx(hh) and abs(top_mid[1]) < 1e-12   # the top points east
    m = F.panels(s, 30, 3, 2, 0.2)
    assert len(m) == 6 and [p["panel"] for p in m] == list(range(1, 7))
    # neighbours along a row are 2*hw*(1-overlap) apart on the tangent plane, at any angle
    d = math.dist(m[0]["centre"], m[1]["centre"])
    assert d == pytest.approx(2 * hw * 0.8)
    assert math.dist(m[0]["centre"], m[3]["centre"]) == pytest.approx(2 * hh * 0.8)


def test_auto_panels_and_parse():
    s = G.Setup("t", "c", 1000, 4.0, (22.3, 14.9))                 # 1.28 x 0.85 deg
    assert F.auto_panels((0.3, 0.3, 0), s, 0, 0.15) == (1, 1)
    c, r = F.auto_panels((3.0, 1.0, 35), s, 0, 0.15)                 # M 31-like
    assert c * r > 2
    c2, r2 = F.auto_panels((3.0, 1.0, 35), s, 35 + 90, 0.15)        # long axis along the frame's width
    assert c2 >= r2 and c2 * r2 <= c * r
    assert F.parse_panels("3x2") == (3, 2) and F.parse_panels("auto") == "auto" and F.parse_panels("2") == (2, 2)
    with pytest.raises(ValueError):
        F.parse_panels("three")


def test_readouts_sampling_and_size():
    t = T.resolve("M 42")
    wide = G.Setup("200", "c", 200, 4.3, (22.3, 14.9))
    long_ = G.Setup("2000", "c", 2000, 2.4, (11.0, 7.0))
    lines, warn = F.readouts(wide, t, {}, 3.0)
    assert "undersampled" in lines[1] and "the target" in lines[2]
    lines, warn = F.readouts(long_, t, {}, 3.0)
    assert "oversampled" in lines[1] and any("larger than the frame" in w for w in warn)
    small = T.resolve("M 57")
    _, warn = F.readouts(wide, small, {}, 3.0)
    assert any("small in this frame" in w for w in warn)
    jup = T.Target("Jupiter", T.PLANET, "Jupiter", "Jupiter")
    _, warn = F.readouts(wide, jup, {"ang_diam": 45.0}, 3.0)
    assert any("Barlow" in w for w in warn)


def test_sampling_warnings_before_shooting():
    """astrocore.advisor's sampling rules: a warning when the seeing setting is under- or
    oversampled; for planets the f-ratio against the pixel size, when the aperture is known."""
    t = T.resolve("M 42")
    wide = G.Setup("200", "c", 200, 4.3, (22.3, 14.9))
    long_ = G.Setup("2000", "c", 2000, 2.4, (11.0, 7.0))
    mid = G.Setup("600", "c", 600, 4.3, (22.3, 14.9))
    _, warn = F.readouts(wide, t, {}, 3.0)
    assert any(w.startswith("200: undersampled") and "longer focal length" in w for w in warn)
    _, warn = F.readouts(long_, t, {}, 3.0)
    assert any(w.startswith("2000: oversampled") and "binning" in w for w in warn)
    lines, warn = F.readouts(mid, t, {}, 3.0)
    assert "well sampled" in lines[1] and not any("sampled" in w for w in warn)
    jup = T.Target("Jupiter", T.PLANET, "Jupiter", "Jupiter")
    mak = G.Setup("Mak", "ASI224", 1250, 3.75, (4.9, 3.7), aperture_mm=90)
    barlow = G.Setup("Mak 3x", "ASI224", 3750, 3.75, (4.9, 3.7), aperture_mm=90)
    lines, warn = F.readouts(mak, jup, {"ang_diam": 45.0}, 3.0)
    assert "well sampled for lucky imaging: f/13.9" in lines[1] and not any("lucky" in w or "f/" in w for w in warn)
    lines, warn = F.readouts(barlow, jup, {"ang_diam": 45.0}, 3.0)
    assert "oversampled for lucky imaging" in lines[1] and any("weaker Barlow" in w for w in warn)
    assert G.sampling_notes(mak, t, 3.0)[0][0].startswith("oversampled: 3.0\" seeing spans")


def test_run_frame_over_a_sky_image(tmp_path):
    calls = []
    s = _settings(panels="2x2", angle_deg=20)
    out = tmp_path / "frame"
    r = F.run_frame(T.resolve("M 42"), dt.date(2026, 12, 1), None, s, out, Rep(), tmp_path, fetch_sky=sky_stand_in(calls))
    assert r["status"] == "ok"
    res = r["result"]
    assert res["sky_image"]["survey"] in ("dss", "panstarrs", "mellinger") and calls
    for name in ("framing.png", "frame.txt", "frame.json", "mosaic.csv"):
        assert (out / name).exists()
    assert len(res["panels"]) == 4 and res["chosen"] == res["setups"][0]["name"]
    rows = list(csv.DictReader(open(out / "mosaic.csv", encoding="utf-8")))
    assert len(rows) == 4 and all(abs(float(x["dec_deg"]) - (-5.39)) < 3.5 for x in rows)
    assert any(p.name.startswith("camera_") for p in out.iterdir())
    n = len(calls)
    r2 = F.run_frame(T.resolve("M 42"), dt.date(2026, 12, 1), None, _settings(panels="2x2", angle_deg=75), tmp_path / "f2",
                     Rep(), tmp_path, fetch_sky=sky_stand_in(calls))
    assert r2["status"] == "ok" and len(calls) == n                  # a new angle: no new download
    r3 = F.run_frame(T.resolve("M 42"), dt.date(2026, 12, 1), None, _settings(), tmp_path / "f3", Rep(), tmp_path / "x",
                     offline=True)
    assert r3["status"] == "ok" and r3["result"]["sky_image"] is None and (tmp_path / "f3" / "framing.png").exists()


def test_camera_view_is_upright(tmp_path):
    """At angle 90 the frame's top points east: in the camera's view east (blue) is up, north (red) right."""
    from astrocore import skyimage
    img, _ = skyimage.get(83.82, -5.39, 6.0, tmp_path, size_px=600, fetch=sky_stand_in())
    s = G.Setup("t", "c", 400, 4.0, (22.0, 22.0))                  # a square sensor, 3.1 deg
    t = T.resolve("M 42")
    for angle, want in ((0, "red_up"), (90, "blue_up")):
        p = F.camera_view(tmp_path / f"v{angle}.png", img, s, angle, 1, 1, 0, t, {}, "M 42")
        v = Image.open(p).convert("RGB")
        w, h = v.size

        def where(col):
            px = [(x, y) for y in range(0, h, 2) for x in range(0, w, 2)  # noqa: B023 (used in this iteration)
                  if all(abs(a - b) < 80 for a, b in zip(v.getpixel((x, y)), col, strict=False))]  # noqa: B023 (used in this iteration)
            return sum(x for x, _ in px) / len(px) / w, sum(y for _, y in px) / len(px) / h  # noqa: B023 (used in this iteration)
        rx, ry = where((255, 0, 0))
        bx, by = where((0, 0, 255))
        if want == "red_up":
            assert ry < 0.45 and abs(rx - 0.5) < 0.1 and bx < 0.45   # north up, east left
        else:
            assert by < 0.45 and abs(bx - 0.5) < 0.1 and rx > 0.55   # east up, north right


def test_cli_frame_offline(tmp_path, capsys):
    from astroplan.cli import main
    rc = main(["frame", "--target", "M 31", "--root", str(tmp_path), "--site", "51.48,0", "--offline",
               "--panels", "auto", "--angle", "35", "--start", "2026-12-01"])
    assert rc == 0
    outs = list((tmp_path / "_processed" / "_plans" / "M 31").glob("frame-2026-12-01_*"))
    assert len(outs) == 1
    j = json.loads((outs[0] / "frame.json").read_text(encoding="utf-8"))
    assert j["angle_deg"] == 35 and len(j["panels"]) >= 1 and j["sky_image"] is None
    assert (outs[0] / "session.json").exists()
    assert main(["frame", "--target", "M 42", "--offline", "--panels", "nonsense"]) == 2


def test_serve_frame(tmp_path):
    from astroplan.serve import Server
    out = io.StringIO()
    srv = Server(_settings(), tmp_path, out=out)
    a = srv.handle({"id": 1, "op": "frame", "target": "M 42", "night": "2026-12-01", "angle": 45, "panels": "2x1",
                    "offline": True, "gear": ["200 mm lens"]})
    assert a["ok"], a
    r = a["result"]
    assert r["angle_deg"] == 45 and r["chosen"] == "200 mm lens" and len(r["panels"]) == 2 and "framing" in r["images"]
    bad = srv.handle({"id": 2, "op": "frame", "target": "Nowhere-at-all 123x", "offline": True})
    assert not bad["ok"]


def _skyview_only(calls):
    """CDS answers 404; SkyView answers each band at the requested size."""
    def fetch(url, timeout):
        u = urllib.parse.urlsplit(url)
        if "cds.unistra.fr" in u.netloc:
            raise OSError("HTTP Error 404: Not Found")
        q = dict(urllib.parse.parse_qsl(u.query))
        calls.append(q["Survey"])
        n = int(q["Pixels"])
        b = io.BytesIO()
        Image.new("L", (n, n), 40).save(b, "JPEG")
        return b.getvalue()
    return fetch


def test_run_frame_asks_skyview_first(tmp_path):
    calls = []
    r = F.run_frame(T.resolve("M 42"), dt.date(2026, 12, 1), None, _settings(image_px=300), tmp_path / "f", Rep(),
                    tmp_path, fetch_sky=_skyview_only(calls))
    sky = r["result"]["sky_image"]
    assert r["status"] == "ok" and sky is not None and "SkyView" in sky["service"] and calls
    calls.clear()
    r = F.run_frame(T.resolve("M 42"), dt.date(2026, 12, 1), None, _settings(image_px=300, fallback=False),
                    tmp_path / "g", Rep(), tmp_path / "other", fetch_sky=_skyview_only(calls))
    assert r["result"]["sky_image"] is not None and calls              # SkyView is first: no fallback needed


# --------------------------------------------------------------------------- the Sun, the Moon and planets drawn

def _night(**v):
    n = {"ra": 100.0, "dec": 22.0, "when": "2026-12-01 23:00", "date": "2026-12-01",
         "best": dt.datetime(2026, 12, 2, 4, 0, tzinfo=dt.timezone.utc)}
    n.update(v)
    return n


def _mean(img, box):
    import numpy as np
    return float(np.asarray(img.convert("L").crop(box), dtype=float).mean())


def _render(lk, r, rot=0.0, size=None):
    from astroplan import discs as DS
    im = DS.render(lk, r, rot)
    n = size or im.size[0]
    bg = Image.new("RGB", (n, n), (0, 0, 0))
    bg.paste(im.convert("RGB"), ((n - im.size[0]) // 2, (n - im.size[1]) // 2), im.getchannel("A"))
    return bg


def test_resolve_the_sun_and_disc_kinds():
    assert T.resolve("Sun").kind == T.SUN and T.resolve("the sun").command == "10"
    assert T.resolve("Sun").moving and T.SUN in T.DISCS and T.DEEPSKY not in T.DISCS
    from astroplan import discs as DS
    assert DS.look(T.resolve("M 42"), {}) is None
    lk = DS.look(T.resolve("Moon"), _night(illum=48.0, psang=280.0, obs_sub_lon=4.0))
    assert lk.illum == pytest.approx(0.48) and lk.sun_pa == pytest.approx(100.0) and lk.diam_arcsec == 1865.0
    assert lk.sub_lon_east == 4.0 and 85 < lk.phase_deg < 95                   # the Moon: east longitude
    mars = DS.look(T.resolve("Mars"), _night(ang_diam=10.0, illum=90.0, obs_sub_lon=120.0, phase=37.0))
    assert mars.sub_lon_east == -120.0 and mars.phase_deg == 37.0              # planets: west longitude
    assert DS.look(T.resolve("Sun"), _night(ang_diam=1940.0)).sun_pa is None
    for name in DS.MAP_FILES.values():
        assert (DS.MAPS / name).is_file()
    assert (DS.MAPS / "saturn_ring.png").is_file() and (DS.MAPS / "CREDITS.txt").is_file()


def test_moon_map_faces_us_and_is_lit_toward_the_sun():
    """With north up the Moon's east longitudes (Mare Crisium, 59 E) are on the right, the sky's west; a
    half Moon with the Sun due west is lit on its right half."""
    from astroplan import discs as DS
    import numpy as np
    full = DS.Look("Moon", T.MOON, 1865.0, 1.0, None, 0.0, 0.0, 0.0, 0.0)
    img = _render(full, 200, size=420)
    crisium = _mean(img, (366, 145, 382, 160))        # 59 E, 17 N: right of centre, a little up
    assert crisium < _mean(img, (300, 60, 330, 90)) - 15     # darker than the highlands north-west of it
    east_white = np.zeros((256, 512, 3), np.float32)
    east_white[:, 256:] = 1.0                          # a stand-in map: east longitudes white
    real = DS._map
    try:
        DS._map = lambda name, width: east_white
        img = _render(full, 200, size=420)
    finally:
        DS._map = real
    assert _mean(img, (240, 110, 380, 310)) > 150 and _mean(img, (40, 110, 180, 310)) < 5   # east is the sky's west
    half = DS.Look("Moon", T.MOON, 1865.0, 0.5, 270.0, 90.0, 0.0, 0.0, 0.0)
    img = _render(half, 200, size=420)
    assert _mean(img, (240, 110, 380, 310)) > 80 and _mean(img, (40, 110, 180, 310)) < 12
    turned = _render(half, 200, rot=90, size=420)       # turned 90 deg clockwise: west is now down
    assert _mean(turned, (110, 240, 310, 380)) > 80 and _mean(turned, (110, 40, 310, 180)) < 12


def test_saturn_rings_and_jupiter_flattening():
    from astroplan import discs as DS
    sat = DS.Look("Saturn", T.PLANET, 17.0, 0.999, 90.0, 5.0, 0.0, 20.0, 0.0)
    img = _render(sat, 60, size=300)                   # rings to 136 px east and west, about 46 px north-south
    assert _mean(img, (150 + 110, 145, 150 + 118, 155)) > 60 and _mean(img, (150 - 118, 145, 150 - 110, 155)) > 60
    assert _mean(img, (140, 150 - 100, 160, 150 - 80)) < 5                       # nothing far north of the globe
    jup = DS.Look("Jupiter", T.PLANET, 45.0, 0.99, 90.0, 10.0, 0.0, 0.0, 0.0)
    img = _render(jup, 100, size=210)
    assert _mean(img, (103, 105 - 90, 107, 105 - 88)) > 40 and _mean(img, (103, 105 - 97, 107, 105 - 95)) < 5
    assert _mean(img, (105 - 98, 103, 105 - 95, 107)) > 20                        # the equator reaches 100 px


def test_sun_picture_cached_and_turned(tmp_path):
    from astroplan import discs as DS
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        im = Image.new("RGB", (1024, 1024), (0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([512 - 480, 512 - 480, 512 + 480, 512 + 480], fill=(200, 200, 200))
        d.ellipse([512 - 30, 512 - 400, 512 + 30, 512 - 340], fill=(10, 10, 10))   # a spot near solar north
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()
    when = dt.datetime(2026, 3, 1, 15, tzinfo=dt.timezone.utc)
    path, note = DS.sun_picture(when, tmp_path, fetch=fetch)
    assert path and "Helioviewer" in note and "SDO,HMI,continuum" in urllib.parse.unquote(calls[0])
    again, note = DS.sun_picture(when, tmp_path, fetch=lambda u, t: pytest.fail("fetched again"))
    assert again == path and "cached" in note
    assert DS.sun_picture(dt.datetime(2026, 3, 2, tzinfo=dt.timezone.utc), tmp_path, offline=True)[0] is None
    sun = DS.Look("Sun", T.SUN, 1920.0, 1.0, None, 0.0, 90.0, 0.0, None, path)    # solar north towards the east
    img = _render(sun, 150, size=310)
    assert _mean(img, (34, 149, 44, 159)) < 60                                     # the spot is east (left)
    assert _mean(img, (155 - 10, 15, 155 + 10, 45)) > 100


def test_frame_a_planet_draws_it(tmp_path, monkeypatch):
    """Framing a planet draws its disc over the survey's stars, with an inset, offline too."""
    night = _night(ang_diam=45.0, illum=99.0, np_ang=15.0, psang=80.0, magnitude=-2.6)
    monkeypatch.setattr(F, "position", lambda *a, **k: (dict(night), None))
    s = _settings()
    tgt = T.resolve("Jupiter")
    r = F.run_frame(tgt, dt.date(2026, 12, 1), None, s, tmp_path / "j", Rep(), tmp_path, offline=True)
    assert r["status"] == "ok"
    txt = (tmp_path / "j" / "frame.txt").read_text(encoding="utf-8")
    assert "Jupiter: a map projected as seen" in txt and "Cassini in 2000" in txt
    cams = [p for p in (tmp_path / "j").iterdir() if p.name.startswith("camera_")]
    assert cams                                                         # a camera view even with no sky image
    ov = Image.open(tmp_path / "j" / "framing.png").convert("RGB")
    w, h = ov.size
    assert max(ov.getpixel((w // 2, h // 2))) > 150                     # the disc at the centre
    sun = F.run_frame(T.resolve("Sun"), dt.date(2026, 12, 1), None, s, tmp_path / "s", Rep(), tmp_path, offline=True)
    assert any("solar filter" in w for w in sun["result"]["warnings"])
    assert "a plain disc" in (tmp_path / "s" / "frame.txt").read_text(encoding="utf-8")   # offline: no SDO picture
