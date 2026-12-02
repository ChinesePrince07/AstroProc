"""Colour sky images around a position, for framing previews: survey cut-outs downloaded once and cached.

The images come from NASA's SkyView or, as the backup, CDS's hips2fits service
(https://alasky.cds.unistra.fr/hips-image-services/hips2fits); neither needs a key. Three colour surveys cover
every field from a few arcminutes to tens of degrees:

    panstarrs   Pan-STARRS DR1 colour (z, z+g, g)   fine detail (about 0.25"/px), north of -30 deg only;
                                                     chosen for fields up to 1 deg
    dss         DSS2 colour (CDS, from the red and blue DSS2 plates)
                                                     the whole sky, about 1.7"/px; most fields
    mellinger   Mellinger's Milky Way panorama       the whole sky, about 36"/px; wide (lens) fields from 8 deg

`choose()` picks one by the field's size and declination (or takes the one asked for); `get()` returns
a square, north-up, east-left gnomonic (TAN) image centred on the position, from the cache when it is
there. The field is rounded up to a ladder of sizes (steps of 2^(1/4)) so a slightly different field
reuses the same image. NASA's SkyView (https://skyview.gsfc.nasa.gov, no key) is asked first: the same
gnomonic, north-up, east-left geometry, from single-band requests merged into colour here (DSS2 red and
blue plates up to 8 deg with green made from the two, as CDS does; Mellinger R/G/B wider). CDS's
hips2fits is the backup (in November 2026 it answered every request with a 404 "page unavailable"),
except for Pan-STARRS colour asked for by name, which only hips2fits has.
Offline (or when nothing answers) only the cache is used; `get()` then returns None with the reason, and
the caller draws without a background.

Credit the survey (`SkyImage.credit`) wherever the picture is shown, and the service that cut it out
(`SkyImage.service`: CDS's hips2fits or NASA's SkyView).

Geometry helpers: `tangent()` and `untangent()` convert between RA/Dec and standard coordinates
(radians on the tangent plane) about a centre, the projection the images use.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import ssl
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path

D2R = math.pi / 180.0

ENDPOINTS = ["https://alasky.cds.unistra.fr/hips-image-services/hips2fits",
             "https://alaskybis.cds.unistra.fr/hips-image-services/hips2fits"]
SKYVIEW = "https://skyview.gsfc.nasa.gov/current/cgi/runquery.pl"
SKYVIEW_CREDIT = "SkyView (NASA/GSFC HEASARC)"
SKYVIEW_DSS_MAX_FOV_DEG = 8.0   # SkyView builds DSS2 from plates: an 8 deg field takes about 36 s a band


@dataclass(frozen=True)
class Survey:
    key: str
    hips: str                 # the HiPS id at CDS
    label: str
    credit: str
    dec_min: float = -90.0    # covers the sky north of this
    skyview: tuple[str, ...] = ()   # SkyView's red, green, blue surveys (asked first); two = red and blue,
                                    # green made from both as in CDS's DSS2 colour
    skyview_scaling: str = ""       # SkyView's brightness scaling ("" = its default)


SURVEYS = {
    "panstarrs": Survey("panstarrs", "CDS/P/PanSTARRS/DR1/color-z-zg-g", "Pan-STARRS DR1 colour",
                        "Pan-STARRS1 Surveys (PS1), PS1 Science Consortium; colour HiPS by CDS",
                        dec_min=-30.0),                   # pixels of about 0.25 arcsec
    "dss": Survey("dss", "CDS/P/DSS2/color", "DSS2 colour",
                  "Digitized Sky Survey (STScI/AURA; Palomar Observatory/Caltech, UK Schmidt Telescope/AAO); "
                  "colour composition by CDS", skyview=("dss2r", "dss2b"), skyview_scaling="Log"),   # pixels of about 1.7 arcsec
    "mellinger": Survey("mellinger", "CDS/P/Mellinger/color", "Mellinger colour panorama",
                        "Milky Way panorama by Axel Mellinger (non-commercial use); HiPS by CDS",
                        skyview=("mell-r", "mell-g", "mell-b")),   # pixels of about 36 arcsec
}
SMALL_FIELD_DEG = 1.0     # auto: Pan-STARRS up to this field (where it covers the sky)
WIDE_FIELD_DEG = 8.0      # auto: Mellinger from this field


def choose(fov_deg: float, dec: float, wanted: str = "auto") -> tuple[Survey, str]:
    """The survey for a square field of fov_deg at declination dec, and why."""
    w = (wanted or "auto").lower()
    if w != "auto":
        if w not in SURVEYS:
            raise ValueError(f"unknown sky survey '{wanted}': auto, " + ", ".join(SURVEYS))
        s = SURVEYS[w]
        if dec < s.dec_min:
            fb = SURVEYS["dss"]
            return fb, f"{s.label} doesn't reach Dec {dec:+.1f}: {fb.label} instead"
        return s, f"{s.label} (chosen in the settings)"
    if fov_deg >= WIDE_FIELD_DEG:
        return SURVEYS["mellinger"], f"a wide field ({fov_deg:.1f} deg): {SURVEYS['mellinger'].label}"
    if fov_deg <= SMALL_FIELD_DEG and dec >= SURVEYS["panstarrs"].dec_min:
        return SURVEYS["panstarrs"], f"a small field ({fov_deg * 60:.0f}'): {SURVEYS['panstarrs'].label}"
    return SURVEYS["dss"], f"{SURVEYS['dss'].label}"


def ladder(fov_deg: float) -> float:
    """fov rounded up to the next step of 2^(1/4) (from 1 arcminute), so near-equal fields share an image."""
    step = 2 ** 0.25
    base = 1 / 60
    n = max(0, math.ceil(math.log(max(fov_deg, base) / base, step) - 1e-9))
    return min(base * step ** n, 180.0)


@dataclass
class SkyImage:
    path: str
    ra: float
    dec: float
    fov_deg: float            # the side of the square image
    size_px: int
    survey: str
    label: str
    credit: str
    source: str               # "cache" or "download"
    endpoint: str = ""
    fetched: str = ""         # when it was downloaded (UTC, ISO)
    service: str = "hips2fits (CDS)"   # what cut it out: "hips2fits (CDS)" or SkyView's credit

    def to_dict(self) -> dict:
        return asdict(self)


def request_params(survey: Survey, ra: float, dec: float, fov_deg: float, size_px: int) -> dict:
    return {"hips": survey.hips, "width": int(size_px), "height": int(size_px), "fov": f"{fov_deg:.6f}",
            "projection": "TAN", "coordsys": "icrs", "ra": f"{ra % 360:.6f}", "dec": f"{dec:.6f}",
            "rotation_angle": "0", "format": "jpg"}


def url_for(endpoint: str, params: dict) -> str:
    return endpoint + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def _key(survey: Survey, ra: float, dec: float, fov_deg: float, size_px: int, source: str = "") -> str:
    text = f"{source}{survey.hips}|{ra % 360:.4f}|{dec:.4f}|{fov_deg:.5f}|{int(size_px)}"
    return hashlib.sha1(text.encode()).hexdigest()[:16]


class CertificateProblem(OSError):
    """The server's certificate could not be verified by any certificate source this Python can use."""


def _open(url: str, timeout_s: float, context: ssl.SSLContext | None = None) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "AstroProc (astrocore.skyimage)"})
    with urllib.request.urlopen(req, timeout=timeout_s, context=context) as r:
        return r.read()


def _is_cert_error(e: BaseException) -> bool:
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None),
                                                                       ssl.SSLCertVerificationError)


def _fallback_contexts() -> list[tuple[str, ssl.SSLContext]]:
    """Other certificate sources to try when Python's own can't verify a server: the operating system's
    verifier (`truststore`, which fetches a missing intermediate certificate as a browser does) and
    `certifi`'s bundle. Verification is never switched off. Those not installed are left out."""
    out: list[tuple[str, ssl.SSLContext]] = []
    try:
        import truststore
        out.append(("the operating system's certificate store (truststore)",
                    truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)))
    except Exception:  # noqa: BLE001 - not installed, or not usable here
        pass
    try:
        import certifi
        out.append(("certifi's certificate bundle", ssl.create_default_context(cafile=certifi.where())))
    except Exception:  # noqa: BLE001
        pass
    return out


def _download(url: str, timeout_s: float) -> bytes:
    try:
        return _open(url, timeout_s)
    except Exception as e:  # noqa: BLE001
        if not _is_cert_error(e):
            raise
        first = e
    for _label, ctx in _fallback_contexts():
        try:
            return _open(url, timeout_s, ctx)
        except Exception as e:  # noqa: BLE001
            if not _is_cert_error(e):
                raise
    reason = getattr(first, "reason", first)
    raise CertificateProblem(
        f"this Python can't verify the server's certificate ({reason}). Run the tool's setup again "
        "(setup.bat, or AstroProc's Set up environment) to install truststore and certifi, or point the SSL_CERT_FILE "
        "environment variable at a CA bundle") from first


def _is_image(data: bytes) -> bool:
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"


def cached(cache_dir: Path, survey: Survey, ra: float, dec: float, fov_deg: float, size_px: int,
           source: str = "") -> SkyImage | None:
    k = _key(survey, ra, dec, fov_deg, size_px, source)
    jpg, meta = Path(cache_dir) / survey.key / f"{k}.jpg", Path(cache_dir) / survey.key / f"{k}.json"
    if not (jpg.is_file() and meta.is_file()):
        return None
    try:
        m = json.loads(meta.read_text(encoding="utf-8"))
    except ValueError:
        return None
    m.update(path=str(jpg), source="cache")
    m.setdefault("service", "hips2fits (CDS)")
    return SkyImage(**{f: m.get(f, "") for f in SkyImage.__dataclass_fields__})


def _save(cache_dir: Path, img: SkyImage, data: bytes, key: str, request: dict) -> SkyImage:
    folder = Path(cache_dir) / img.survey
    folder.mkdir(parents=True, exist_ok=True)
    jpg = folder / f"{key}.jpg"
    tmp = jpg.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(jpg)
    img.path = str(jpg)
    meta = img.to_dict()
    meta.pop("path"), meta.pop("source")
    meta["request"] = request
    (folder / f"{key}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return img


# --------------------------------------------------------------------------- SkyView (asked first)

def skyview_survey(sv: Survey, fov_deg: float) -> Survey:
    """The survey SkyView draws for a field: the one asked for when SkyView has it (DSS2, Mellinger),
    else DSS2 (Pan-STARRS fields); Mellinger past SKYVIEW_DSS_MAX_FOV_DEG, where DSS2 is too slow."""
    if fov_deg > SKYVIEW_DSS_MAX_FOV_DEG:
        return SURVEYS["mellinger"]
    return sv if sv.skyview else SURVEYS["dss"]


def skyview_params(survey: Survey, band: str, ra: float, dec: float, fov_deg: float, size_px: int) -> dict:
    p = {"Position": f"{ra % 360:.6f},{dec:.6f}", "Survey": band, "Pixels": int(size_px), "Size": f"{fov_deg:.6f}",
         "Projection": "Tan", "Coordinates": "J2000", "Rotation": "0", "Return": "JPEG"}
    if survey.skyview_scaling:
        p["Scaling"] = survey.skyview_scaling
    return p


def _band(data: bytes, size_px: int):
    """One SkyView band as a float array, or None when it isn't a size_px square image (SkyView answers a
    "no data" picture of another size)."""
    import io

    import numpy as np
    from PIL import Image
    if not _is_image(data):
        return None
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:  # noqa: BLE001 - not a readable image
        return None
    if im.size != (size_px, size_px):
        return None
    return np.asarray(im.convert("L"), dtype=float)


def _merge(bands) -> bytes:
    """Red, green and blue bands (or red and blue, green their mean) into one colour JPEG, each balanced on
    its own sky: the median
    background set to the same dark grey and the 99.8th percentile to white, so the colour isn't
    tinted by the surveys' different plate depths."""
    import io

    import numpy as np
    from PIL import Image
    out = []
    for a in bands:
        lo, hi = np.percentile(a, [50, 99.8])
        hi = max(hi, lo + 1.0)
        out.append(np.clip(0.08 + 0.92 * (a - lo) / (hi - lo), 0, 1))
    if len(out) == 2:
        out.insert(1, (out[0] + out[1]) / 2)
    rgb = (np.stack(out, axis=-1) * 255 + 0.5).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(b, "JPEG", quality=90)
    return b.getvalue()


def from_skyview(ra: float, dec: float, fov_deg: float, size_px: int, sv: Survey, fetch, timeout_s: float,
                 cache_dir: Path) -> tuple[SkyImage | None, str]:
    """The field from SkyView, its bands fetched at once and merged. Returns (image or None, note)."""
    from concurrent.futures import ThreadPoolExecutor
    sk = skyview_survey(sv, fov_deg)
    host = urllib.parse.urlsplit(SKYVIEW).netloc
    reqs = [skyview_params(sk, b, ra, dec, fov_deg, size_px) for b in sk.skyview]
    urls = [SKYVIEW + "?" + urllib.parse.urlencode(p) for p in reqs]

    def one(url):
        try:
            return fetch(url, timeout_s), None
        except Exception as e:  # noqa: BLE001
            return None, f"{type(e).__name__}: {getattr(e, 'reason', None) or e}"

    with ThreadPoolExecutor(max_workers=len(urls)) as pool:
        got = list(pool.map(one, urls))
    bands = []
    for (data, err), band in zip(got, sk.skyview, strict=True):
        if err:
            return None, f"{host}: {band}: {err}"
        a = _band(data, size_px)
        if a is None:
            return None, f"{host}: no {band} image of this field"
        bands.append(a)
    credit = sk.credit
    for cds in ("; colour composition by CDS", "; colour HiPS by CDS", "; HiPS by CDS"):
        credit = credit.replace(cds, "")                  # SkyView drew it, not CDS
    img = SkyImage("", ra % 360, dec, fov_deg, size_px, sk.key, f"{sk.label} (SkyView)", credit, "download",
                   SKYVIEW, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), SKYVIEW_CREDIT)
    return _save(cache_dir, img, _merge(bands), _key(sk, ra, dec, fov_deg, size_px, "skyview|"),
                 {"skyview": reqs}), f"sky image from SkyView ({sk.label}, bands merged into colour)"


def _from_hips2fits(ra: float, dec: float, fov: float, size_px: int, sv: Survey, fetch, timeout_s: float,
                    cache_dir: Path, endpoints: list[str] | None) -> tuple[SkyImage | None, str]:
    """The field from CDS's hips2fits, its servers tried in turn. Returns (image or None, note)."""
    params = request_params(sv, ra, dec, fov, size_px)
    errors = []
    for ep in (endpoints or ENDPOINTS):
        url = url_for(ep, params)
        try:
            data = fetch(url, timeout_s)
        except Exception as e:  # noqa: BLE001 - offline, blocked, server error
            why = getattr(e, "reason", None) or e
            errors.append(f"{urllib.parse.urlsplit(ep).netloc}: {type(e).__name__}: {why}")
            continue
        if not _is_image(data):
            errors.append(f"{urllib.parse.urlsplit(ep).netloc}: answered with a page, not an image")
            continue
        img = SkyImage("", ra % 360, dec, fov, size_px, sv.key, sv.label, sv.credit, "download",
                       ep, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        return _save(cache_dir, img, data, _key(sv, ra, dec, fov, size_px), params), \
            f"sky image from hips2fits (CDS, {sv.label})"
    return None, "; ".join(errors)


def order(sv: Survey, wanted: str = "auto") -> list[str]:
    """The services to try, first to last: NASA's SkyView first (it answers reliably), CDS's hips2fits as
    the backup; hips2fits first only when its own survey is asked for by name and SkyView hasn't it
    (Pan-STARRS colour)."""
    if (wanted or "auto").lower() == sv.key and not sv.skyview:
        return ["hips2fits", "skyview"]
    return ["skyview", "hips2fits"]


def get(ra: float, dec: float, fov_deg: float, cache_dir: Path, *, size_px: int = 1200, survey: str = "auto",
        endpoints: list[str] | None = None, timeout_s: float = 60.0, offline: bool = False,
        fetch=None, fallback: bool = True) -> tuple[SkyImage | None, list[str]]:
    """A square colour image of the sky centred on (ra, dec), fov_deg on a side (rounded up by `ladder`),
    north up and east left. Returns (image or None, notes). NASA's SkyView is asked first and CDS's
    hips2fits is the backup (see `order`); with `fallback` off only the first is used.
    `fetch(url, timeout_s) -> bytes` stands in for the download in tests."""
    notes: list[str] = []
    fov = ladder(fov_deg)
    sv, why = choose(fov, dec, survey)
    services = order(sv, survey)
    if not fallback:
        services = services[:1]
    first = skyview_survey(sv, fov) if services[0] == "skyview" else sv
    if services[0] == "skyview" and first.key != sv.key:
        why = f"{first.label} from SkyView (backup: {sv.label} from hips2fits)" if len(services) > 1 else \
            f"{first.label} from SkyView"
    notes.append(f"sky image: {why}")
    size_px = int(max(64, min(size_px, 4000)))
    for svc in services:                                 # anything already cached, the first service's first
        hit = (cached(cache_dir, skyview_survey(sv, fov), ra, dec, fov, size_px, "skyview|") if svc == "skyview"
               else cached(cache_dir, sv, ra, dec, fov, size_px))
        if hit is not None:
            return hit, notes
    if offline:
        notes.append("offline: no sky image of this field in the cache yet (the chart is drawn without one)")
        return None, notes
    fetch = fetch or _download
    errors = []
    for i, svc in enumerate(services):
        if svc == "skyview":
            img, note = from_skyview(ra, dec, fov, size_px, sv, fetch, timeout_s, cache_dir)
        else:
            img, note = _from_hips2fits(ra, dec, fov, size_px, sv, fetch, timeout_s, cache_dir, endpoints)
        if img is not None:
            if i:
                notes.append(f"{services[0]} gave no image (" + "; ".join(errors) + "): " + note)
            return img, notes
        errors.append(note)
    notes.append("sky image not downloaded (" + "; ".join(errors) + "): the chart is drawn without one")
    return None, notes


# --------------------------------------------------------------------------- the tangent plane

def tangent(ra: float, dec: float, ra0: float, dec0: float) -> tuple[float, float] | None:
    """Standard coordinates (xi east, eta north; radians on the tangent plane) of (ra, dec) about
    (ra0, dec0), all in degrees; None on the far side of the sky."""
    a, d, a0, d0 = ra * D2R, dec * D2R, ra0 * D2R, dec0 * D2R
    c = math.sin(d0) * math.sin(d) + math.cos(d0) * math.cos(d) * math.cos(a - a0)
    if c <= 1e-9:
        return None
    xi = math.cos(d) * math.sin(a - a0) / c
    eta = (math.cos(d0) * math.sin(d) - math.sin(d0) * math.cos(d) * math.cos(a - a0)) / c
    return xi, eta


def untangent(xi: float, eta: float, ra0: float, dec0: float) -> tuple[float, float]:
    """RA, Dec (degrees) of standard coordinates (xi, eta) about (ra0, dec0)."""
    a0, d0 = ra0 * D2R, dec0 * D2R
    den = math.cos(d0) - eta * math.sin(d0)
    a = a0 + math.atan2(xi, den)
    d = math.atan2(math.sin(d0) + eta * math.cos(d0), math.hypot(xi, den))
    return (a / D2R) % 360, d / D2R
