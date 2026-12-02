"""Download Hubble's OPAL maps and turn them into the small files tools/opal_balance.py reads.

    python tools/opal_maps.py <folder> [planet ...]

For each planet (Jupiter, Saturn, Uranus, Neptune) and each year, the first rotation with all three
filters (Jupiter and Saturn F631N, F502N, F467M; Uranus and Neptune F657N, F547M, F467M) is
downloaded from MAST (https://archive.stsci.edu/hlsp/opal, about 26 MB a map for Jupiter, less for
the others) into <folder>/<planet>/, with each year's README (its Minnaert k and I/F factor per
filter). The maps are binned to about 0.3 degrees per pixel and written as
<folder>/maps/<planet>_<year><rotation>.npz (R, G, B as I/F with the limb darkening removed, k, iof,
filters, date). Files already there are kept.

OPAL: NASA/ESA HST, program GO13937 (PI A. Simon), archived by STScI;
http://dx.doi.org/10.17909/T9G593.
"""
from __future__ import annotations

import os
import re
import sys
import urllib.request

import numpy as np

SITE = "https://archive.stsci.edu"
FILTERS = {"jupiter": ("f631n", "f502n", "f467m"), "saturn": ("f631n", "f502n", "f467m"),
           "uranus": ("f657n", "f547m", "f467m"), "neptune": ("f657n", "f547m", "f467m")}


def _get(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def links(planet):
    """{(year, rotation): {filter: url}} and the README urls, from the cycle pages."""
    maps, readmes = {}, set()
    for cycle in range(22, 40):
        try:
            html = _get(f"{SITE}/hlsp/opal/opal-{planet}-cycle-{cycle}").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - no such cycle (yet)
            continue
        for u in re.findall(r'https://archive\.stsci\.edu/[^"]+_v1_globalmap\.fits', html):
            m = re.search(rf"_{planet}-(\d{{4}})([a-z]?)_([a-z0-9]+)_v1", u)
            if m and m.group(3) in FILTERS[planet]:
                maps.setdefault((m.group(1), m.group(2)), {})[m.group(3)] = u
        readmes |= {u for u in re.findall(r'https://archive\.stsci\.edu/[^"]+readme\.txt', html)
                    if "jupiter-saturn-uranus-neptune" not in u}
    return maps, sorted(readmes)


def read_fits(path):
    """The primary image of a FITS file (float32) and its header (no astropy needed)."""
    with open(path, "rb") as fh:
        hdr = {}
        done = False
        while not done:
            blk = fh.read(2880)
            for i in range(36):
                card = blk[i * 80:(i + 1) * 80].decode("ascii", "replace")
                key = card[:8].strip()
                if key == "END":
                    done = True
                    break
                if card[8:10] == "= ":
                    hdr[key] = card[10:].split("/")[0].strip().strip("'").strip()
        bp, nx, ny = int(hdr["BITPIX"]), int(hdr["NAXIS1"]), int(hdr["NAXIS2"])
        dt = {-32: ">f4", -64: ">f8", 16: ">i2", 32: ">i4"}[bp]
        a = np.frombuffer(fh.read(nx * ny * abs(bp) // 8), dtype=dt).reshape(ny, nx).astype(np.float32)
    return a * float(hdr.get("BSCALE") or 1) + float(hdr.get("BZERO") or 0), hdr


def minnaert(readme_dir, planet, year, filt):
    """(Minnaert k, I/F factor) of a filter from that year's README, or (nan, nan)."""
    for name in sorted(os.listdir(readme_dir)):
        if f"_{planet}-{year}" not in name:
            continue
        for line in open(os.path.join(readme_dir, name), errors="replace"):
            m = re.match(rf"\s*{filt}\s+([0-9.]+)\s+([0-9.]+)", line, re.I)
            if m:
                return float(m.group(1)), float(m.group(2))
    return float("nan"), float("nan")


def binned(a):
    a = np.where(np.isfinite(a) & (a > 0), a, np.nan)
    b = 3 if a.shape[1] >= 3000 else (2 if a.shape[1] >= 1500 else 1)
    if b == 1:
        return a
    ny, nx = a.shape[0] // b * b, a.shape[1] // b * b
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return np.nanmean(a[:ny, :nx].reshape(ny // b, b, nx // b, b), axis=(1, 3))


def main(folder, planets):
    rd = os.path.join(folder, "readme")
    os.makedirs(rd, exist_ok=True)
    os.makedirs(os.path.join(folder, "maps"), exist_ok=True)
    for planet in planets:
        maps, readmes = links(planet)
        for u in readmes:
            f = os.path.join(rd, os.path.basename(u))
            if not os.path.exists(f):
                open(f, "wb").write(_get(u))
        years = {}
        for (y, rot), by in sorted(maps.items()):
            if len(by) == 3 and y not in years:
                years[y] = (rot, by)
        os.makedirs(os.path.join(folder, planet), exist_ok=True)
        for y, (rot, by) in sorted(years.items()):
            out = os.path.join(folder, "maps", f"{planet}_{y}{rot}.npz")
            if os.path.exists(out):
                continue
            chans, ks, iofs, hdr = [], [], [], {}
            for filt in FILTERS[planet]:
                f = os.path.join(folder, planet, os.path.basename(by[filt]))
                if not os.path.exists(f):
                    open(f + ".part", "wb").write(_get(by[filt]))
                    os.replace(f + ".part", f)
                a, hdr = read_fits(f)
                k, s = minnaert(rd, planet, y, filt)
                chans.append(binned(a).astype(np.float32))
                ks.append(k)
                iofs.append(s)
            np.savez_compressed(out, R=chans[0], G=chans[1], B=chans[2], k=np.array(ks), iof=np.array(iofs),
                                filters=np.array(FILTERS[planet]), date=hdr.get("DATE-OBS", ""))
            print(out, chans[0].shape, ks)


if __name__ == "__main__":
    main(sys.argv[1], [p.lower() for p in sys.argv[2:]] or list(FILTERS))
