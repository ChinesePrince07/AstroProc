"""astrocore.skyimage: survey choice, the field ladder, the cache, endpoints in turn, offline, and the
tangent plane. The download is a stand-in (no network)."""
import io
import math
import urllib.parse

import pytest
from PIL import Image

from astrocore import skyimage as S


def _jpeg(n=64, colour=(40, 60, 90)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (n, n), colour).save(b, "JPEG")
    return b.getvalue()


def test_choose_by_field_and_declination():
    assert S.choose(0.5, 20)[0].key == "panstarrs"
    assert S.choose(0.5, -45)[0].key == "dss"            # Pan-STARRS doesn't reach -45
    assert S.choose(2.0, 20)[0].key == "dss"
    assert S.choose(12.0, 20)[0].key == "mellinger"
    sv, why = S.choose(0.5, -60, "panstarrs")
    assert sv.key == "dss" and "doesn't reach" in why
    assert S.choose(3.0, 10, "mellinger")[0].key == "mellinger"
    with pytest.raises(ValueError):
        S.choose(1, 0, "sdss")


def test_ladder_rounds_up_and_shares():
    for f in (0.02, 0.37, 1.7, 9.9, 60.0):
        lf = S.ladder(f)
        assert f <= lf < f * 2 ** 0.25 + 1e-9
    assert S.ladder(1.70) == S.ladder(1.72)


def test_tangent_round_trip():
    for ra0, dec0 in ((83.82, -5.39), (10.0, 89.0), (359.9, 0.0), (200.0, -70.0)):
        for dra, ddec in ((0.5, 0.3), (-1.2, 0.8), (3.0, -2.0)):
            ra, dec = (ra0 + dra / max(math.cos(math.radians(dec0)), 0.2)) % 360, max(-89.9, min(89.9, dec0 + ddec))
            xi, eta = S.tangent(ra, dec, ra0, dec0)
            r2, d2 = S.untangent(xi, eta, ra0, dec0)
            assert abs(((r2 - ra + 180) % 360) - 180) * math.cos(math.radians(dec)) < 1e-9 and abs(d2 - dec) < 1e-9
    assert S.tangent(83.82 + 180, 5.39, 83.82, -5.39) is None
    xi, eta = S.tangent(84.0, -5.39, 83.82, -5.39)
    assert xi > 0 and abs(eta) < 1e-3                     # east is +xi


def test_get_downloads_then_caches(tmp_path):
    calls = []

    def fetch(url, timeout):
        if "skyview" in url:
            raise OSError("SkyView down")                # so hips2fits, the backup, answers
        calls.append(url)
        return _jpeg()
    img, notes = S.get(83.82, -5.39, 1.7, tmp_path, size_px=500, fetch=fetch)
    assert img.source == "download" and img.survey == "dss" and img.size_px == 500
    assert img.fov_deg >= 1.7 and Image.open(img.path).size == (64, 64)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(calls[0]).query))
    assert q["hips"] == "CDS/P/DSS2/color" and q["projection"] == "TAN" and q["format"] == "jpg"
    assert q["width"] == q["height"] == "500" and float(q["ra"]) == pytest.approx(83.82)
    img2, _ = S.get(83.82, -5.39, 1.72, tmp_path, size_px=500, fetch=fetch)
    assert img2.source == "cache" and img2.path == img.path and len(calls) == 1
    img3, _ = S.get(83.82, -5.39, 1.72, tmp_path, size_px=500, offline=True)
    assert img3 is not None and img3.source == "cache"


def test_endpoints_in_turn_and_pages_refused(tmp_path):
    seen = []

    def fetch(url, timeout):
        if "skyview" in url:
            raise OSError("SkyView down")
        seen.append(urllib.parse.urlsplit(url).netloc)
        if len(seen) == 1:
            return b"<!doctype html><title>Page unavailable</title>"
        return _jpeg()
    img, notes = S.get(10, 41, 3.0, tmp_path, fetch=fetch)
    assert img is not None and seen == ["alasky.cds.unistra.fr", "alaskybis.cds.unistra.fr"]
    assert img.endpoint.startswith("https://alaskybis")

    def down(url, timeout):
        raise OSError("no route")
    none, notes = S.get(10, 41, 30.0, tmp_path, fetch=down)
    assert none is None and "not downloaded" in notes[-1] and "no route" in notes[-1]


def test_offline_without_cache(tmp_path):
    img, notes = S.get(10, 41, 3.0, tmp_path, offline=True, fetch=lambda u, t: pytest.fail("downloaded offline"))
    assert img is None and "offline" in notes[-1]


def _cert_error():
    import ssl
    import urllib.error
    return urllib.error.URLError(ssl.SSLCertVerificationError(
        1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate"))


def test_certificate_error_retries_with_other_sources(monkeypatch):
    """Python's own certificates can't verify the server: the next certificate source is tried."""
    import ssl
    ctx_other = ssl.create_default_context()
    seen = []

    def opener(url, timeout, context=None):
        seen.append(context)
        if context is None:
            raise _cert_error()
        return b"\xff\xd8\xff-ok"

    monkeypatch.setattr(S, "_open", opener)
    monkeypatch.setattr(S, "_fallback_contexts", lambda: [("stand-in", ctx_other)])
    assert S._download("https://x/y", 5) == b"\xff\xd8\xff-ok"
    assert seen == [None, ctx_other]                      # default first, then the fallback; never unverified


def test_certificate_error_with_no_source_says_what_to_do(monkeypatch):
    def opener(url, timeout, context=None):
        raise _cert_error()

    monkeypatch.setattr(S, "_open", opener)
    monkeypatch.setattr(S, "_fallback_contexts", lambda: [])
    with pytest.raises(S.CertificateProblem) as ei:
        S._download("https://x/y", 5)
    assert "setup" in str(ei.value) and "SSL_CERT_FILE" in str(ei.value)


def test_other_errors_are_not_retried(monkeypatch):
    calls = []

    def opener(url, timeout, context=None):
        calls.append(context)
        raise TimeoutError("timed out")

    monkeypatch.setattr(S, "_open", opener)
    monkeypatch.setattr(S, "_fallback_contexts", lambda: pytest.fail("fell back on a timeout"))
    with pytest.raises(TimeoutError):
        S._download("https://x/y", 5)
    assert calls == [None]


def test_get_reports_the_reason_not_the_wrapper(tmp_path):
    def fetch(url, timeout):
        raise _cert_error()

    none, notes = S.get(10, 41, 3.0, tmp_path, fetch=fetch)
    assert none is None and "unable to get local issuer certificate" in notes[-1]
    assert "<urlopen error" not in notes[-1]


# --------------------------------------------------------------------------- SkyView first, hips2fits the backup

def _skyview_stand_in(calls, size=None, missing=()):
    """hips2fits answers CDS's 404 page; SkyView answers each band as a grey image of the requested size
    with a bright spot north of centre (or, for a band in `missing`, its 200x150 "no data" picture)."""
    from PIL import ImageDraw

    def fetch(url, timeout):
        u = urllib.parse.urlsplit(url)
        if "cds.unistra.fr" in u.netloc:
            raise OSError("HTTP Error 404: Not Found")
        q = dict(urllib.parse.parse_qsl(u.query))
        calls.append(q)
        n = int(q["Pixels"]) if size is None else size
        if q["Survey"] in missing:
            n = None
        im = Image.new("L", (200, 150) if n is None else (n, n), 30)
        if n:
            d = ImageDraw.Draw(im)
            d.ellipse([n / 2 - 4, n * 0.25 - 4, n / 2 + 4, n * 0.25 + 4], fill=240)   # north of centre
        b = io.BytesIO()
        im.save(b, "JPEG")
        return b.getvalue()
    return fetch


def test_skyview_first(tmp_path):
    calls = []
    img, notes = S.get(83.82, -5.39, 3.0, tmp_path, size_px=200, fetch=_skyview_stand_in(calls))
    assert img is not None and img.survey == "dss" and img.service == S.SKYVIEW_CREDIT
    assert "SkyView" in img.label and img.endpoint == S.SKYVIEW
    assert "CDS" not in img.credit and "Digitized Sky Survey" in img.credit
    assert sorted(q["Survey"] for q in calls) == ["dss2b", "dss2r"]     # green made from both
    q = calls[0]
    assert q["Projection"] == "Tan" and q["Coordinates"] == "J2000" and q["Scaling"] == "Log"
    assert float(q["Size"]) == pytest.approx(img.fov_deg) and q["Pixels"] == "200"
    assert not any("gave no image" in n for n in notes)              # SkyView answered first
    rgb = Image.open(img.path)
    assert rgb.mode == "RGB" and rgb.size == (200, 200)
    px = rgb.load()
    assert min(px[100, 50]) > 200 and max(px[100, 150]) < 80          # still north up after merging
    calls.clear()
    again, _ = S.get(83.82, -5.39, 3.0, tmp_path, size_px=200, fetch=_skyview_stand_in(calls))
    assert again.source == "cache" and again.service == S.SKYVIEW_CREDIT and calls == []


def test_hips2fits_is_the_backup(tmp_path):
    seen = []

    def fetch(url, timeout):
        seen.append(urllib.parse.urlsplit(url).netloc)
        if "skyview" in url:
            raise OSError("HTTP Error 503: Service Unavailable")
        return _jpeg()
    img, notes = S.get(83.82, -5.39, 3.0, tmp_path, size_px=200, fetch=fetch)
    assert img is not None and img.service == "hips2fits (CDS)" and img.survey == "dss"
    assert seen[0] == "skyview.gsfc.nasa.gov" and seen[-1] == "alasky.cds.unistra.fr"
    assert "skyview gave no image" in notes[-1] and "503" in notes[-1]


def test_panstarrs_by_name_asks_hips2fits_first(tmp_path):
    seen = []

    def fetch(url, timeout):
        seen.append(urllib.parse.urlsplit(url).netloc)
        return _jpeg()
    assert S.order(S.SURVEYS["panstarrs"], "panstarrs") == ["hips2fits", "skyview"]
    assert S.order(S.SURVEYS["panstarrs"], "auto") == ["skyview", "hips2fits"]
    img, _ = S.get(83.82, 20.0, 0.5, tmp_path, size_px=200, survey="panstarrs", fetch=fetch)
    assert img.survey == "panstarrs" and seen == ["alasky.cds.unistra.fr"]


def test_skyview_survey_by_field():
    assert S.skyview_survey(S.SURVEYS["panstarrs"], 0.5).key == "dss"     # SkyView has no Pan-STARRS colour
    assert S.skyview_survey(S.SURVEYS["dss"], 8.0).key == "dss"
    assert S.skyview_survey(S.SURVEYS["dss"], 9.0).key == "mellinger"     # DSS2 is too slow this wide
    assert S.skyview_survey(S.SURVEYS["mellinger"], 20.0).key == "mellinger"


def test_skyview_wide_field_uses_mellinger_unscaled(tmp_path):
    calls = []
    img, _ = S.get(83.82, -5.39, 20.0, tmp_path, size_px=120, fetch=_skyview_stand_in(calls))
    assert img.survey == "mellinger"
    assert sorted(q["Survey"] for q in calls) == ["mell-b", "mell-g", "mell-r"]
    assert all("Scaling" not in q for q in calls)                     # Log scaling turns Mellinger black


def test_skyview_no_data_picture_is_refused(tmp_path):
    calls = []
    img, notes = S.get(10, 41, 3.0, tmp_path, size_px=200, fetch=_skyview_stand_in(calls, missing=("dss2r",)))
    assert img is None and "no dss2r image" in notes[-1] and "not downloaded" in notes[-1]


def test_fallback_off(tmp_path):
    """With fallback off only the first service (SkyView) is asked."""
    seen = []

    def fetch(url, timeout):
        seen.append(urllib.parse.urlsplit(url).netloc)
        raise OSError("down")
    img, notes = S.get(10, 41, 3.0, tmp_path, fetch=fetch, fallback=False)
    assert img is None and set(seen) == {"skyview.gsfc.nasa.gov"} and "cds" not in notes[-1]
