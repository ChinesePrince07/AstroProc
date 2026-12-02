"""Gaia DR3 stars around a position (VizieR, cached), and what their colours say.

* fetch_catalog: RA, Dec, G and BP-RP of the stars in a circle, from VizieR's Gaia DR3 table
  (I/355/gaiadr3); answers are kept in a cache folder, so a field is downloaded once.
* gaia_v: Johnson V from G and BP-RP (cometproc's photometry).
* teff_from_bprp: a star's temperature from BP-RP (deepskyproc's photometric colour).

Needs internet the first time a field is used; without it the tools fall back (and say so).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

VIZIER = "https://vizier.cds.unistra.fr/viz-bin/asu-tsv"
# VizieR's mirrors, tried in turn when one doesn't answer (Strasbourg, Harvard, Pune, Tokyo)
MIRRORS = [VIZIER, "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv", "https://vizier.iucaa.in/viz-bin/asu-tsv",
           "https://vizier.nao.ac.jp/viz-bin/asu-tsv"]
_OFFLINE = ""          # set once no server answered: later fields in the same run don't wait again


def gaia_v(g: float, bprp: float) -> float:
    """Johnson V from Gaia G and BP-RP (Riello et al. 2021): G - V = -0.02704 + 0.01424 c - 0.2156 c² + 0.01426 c³."""
    c = bprp
    return g - (-0.02704 + 0.01424 * c - 0.2156 * c * c + 0.01426 * c ** 3)


def parse_vizier(text: str) -> list[dict]:
    """Rows of a VizieR asu-tsv answer with RA_ICRS, DE_ICRS, Gmag, BP-RP."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    hdr = next((i for i, ln in enumerate(lines) if "RA_ICRS" in ln), None)
    if hdr is None:
        return []
    cols = [c.strip() for c in lines[hdr].split("\t")]
    ix = {k: cols.index(k) for k in ("RA_ICRS", "DE_ICRS", "Gmag", "BP-RP") if k in cols}
    out = []
    for ln in lines[hdr + 1:]:
        f = ln.split("\t")
        try:
            ra, de, g = float(f[ix["RA_ICRS"]]), float(f[ix["DE_ICRS"]]), float(f[ix["Gmag"]])
        except (ValueError, IndexError, KeyError):
            continue
        try:
            c = float(f[ix["BP-RP"]])
        except (ValueError, IndexError, KeyError):
            c = float("nan")
        out.append({"ra": ra, "dec": de, "g": g, "bprp": c, "v": gaia_v(g, c) if math.isfinite(c) else float("nan")})
    return out


TILE_DEG = 1.25         # wider fields are asked for in cones of this radius: one 3-degree cone of Gaia
                        # takes VizieR minutes to answer, a few 1-degree cones seconds each


def _tiles(ra: float, dec: float, radius_deg: float) -> list[tuple[float, float, float]]:
    """Cones of TILE_DEG covering a circle (a hexagonal-ish grid in the sky's tangent plane)."""
    if radius_deg <= 1.5 * TILE_DEG:
        return [(ra, dec, radius_deg)]
    step = TILE_DEG * 1.5
    n = int(math.ceil(radius_deg / step))
    out = []
    cd = math.cos(math.radians(dec))
    for j in range(-n, n + 1):
        for i in range(-n - 1, n + 2):
            x = (i + (0.5 if j % 2 else 0.0)) * step
            y = j * step * 0.866
            if math.hypot(x, y) > radius_deg + TILE_DEG:
                continue
            d = max(-89.9, min(89.9, dec + y))
            out.append(((ra + x / max(cd, 0.05)) % 360.0, d, TILE_DEG))
    return out


def _ask(params: dict, timeout_s: float) -> tuple[str | None, list[str], str]:
    """One VizieR query, tried on each mirror in turn: (answer text or None, errors, server)."""
    import urllib.parse
    import urllib.request
    query = urllib.parse.urlencode(params)
    errors = []
    for server in MIRRORS:
        host = urllib.parse.urlparse(server).netloc
        try:
            with urllib.request.urlopen(server + "?" + query, timeout=timeout_s) as r:
                text = r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - try the next mirror
            errors.append(f"{host}: {type(e).__name__}: {getattr(e, 'reason', e)}")
            continue
        if "RA_ICRS" not in text:
            errors.append(f"{host}: no Gaia stars in the answer")
            continue
        return text, errors, host
    return None, errors, ""


def fetch_catalog(ra: float, dec: float, radius_deg: float, mag_limit: float, cache_dir: Path | None,
                  timeout_s: float = 120) -> dict:
    params = {"-source": "I/355/gaiadr3", "-out": "RA_ICRS,DE_ICRS,Gmag,BP-RP", "-c": f"{ra:.5f} {dec:+.5f}",
              "-c.rd": f"{radius_deg:.4f}", "-out.max": "20000", "Gmag": f"<{mag_limit:.1f}"}
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir / f"gaia_{key}.tsv" if cache_dir else None
    if cached and cached.exists():
        stars = parse_vizier(cached.read_text(encoding="utf-8"))
        if stars:
            return {"ok": True, "stars": stars, "source": f"cache {cached.name}"}
    global _OFFLINE
    if _OFFLINE:
        return {"ok": False, "error": _OFFLINE}
    texts, hosts, errors = [], [], []
    for tra, tdec, trad in _tiles(ra, dec, radius_deg):
        p = dict(params, **{"-c": f"{tra:.5f} {tdec:+.5f}", "-c.rd": f"{trad:.4f}"})
        text, errs, host = _ask(p, timeout_s)
        errors += errs
        if host and host not in hosts:
            hosts.append(host)
        if text is None:
            _OFFLINE = ("Gaia (VizieR) not reachable on any of its servers -- is Python allowed through the "
                        "firewall? (" + "; ".join(errors[-len(MIRRORS):]) + ")")
            return {"ok": False, "error": _OFFLINE}
        texts.append(text)
    # one table: the first answer's header, then every answer's rows, each star once
    seen, rows, header = set(), [], None
    for text in texts:
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
        h = next((i for i, ln in enumerate(lines) if "RA_ICRS" in ln), None)
        if h is None:
            continue
        if header is None:
            header = lines[h:h + 1]
        for ln in lines[h + 1:]:
            f = ln.split("\t")
            try:
                k = (round(float(f[0]), 5), round(float(f[1]), 5))
            except (ValueError, IndexError):
                continue                               # the units / dashes lines under the header
            if k not in seen:
                seen.add(k)
                rows.append(ln)
    text = "\n".join((header or []) + rows) + "\n"
    stars = parse_vizier(text)
    if not stars:
        return {"ok": False, "error": "no Gaia stars in the answer"}
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(text, encoding="utf-8")
    n = len(texts)
    return {"ok": True, "stars": stars,
            "source": f"VizieR Gaia DR3 ({', '.join(hosts)}" + (f", {n} cones)" if n > 1 else ")")}


def teff_from_bprp(bprp: float) -> float:
    """Effective temperature (K) of a dwarf star from its Gaia BP-RP colour, solar metallicity
    (Mucciarelli & Bellazzini 2020: 5040 / T = 0.4929 + 0.5092 c - 0.0353 c^2). The Sun
    (BP-RP 0.82) comes out near 5680 K, an A0 star (0.0) near 10200 K, an M dwarf (2.0) 3700 K.
    Colours outside -0.4 .. 3.5 are clipped; reddening by dust is not removed (it is part of
    how the star looks)."""
    c = min(max(float(bprp), -0.4), 3.5)
    theta = 0.4929 + 0.5092 * c - 0.0353 * c * c
    return 5040.0 / max(theta, 0.2)
