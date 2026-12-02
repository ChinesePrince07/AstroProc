"""Download the planet and Moon maps used by astroplan's framing preview and save the small copies
bundled in astroplan/data/maps/ (run only to remake them; the copies are in the repository).

    python tools/build_maps.py [--out astroplan/data/maps]

Every map is a simple-cylindrical (equirectangular) map, north up, longitude increasing eastward
from -180 at the left edge (0 in the middle). Sources and licences (also in maps/CREDITS.txt and the
suite's DATA-CREDITS.md):

  moon         NASA's Scientific Visualization Studio, CGI Moon Kit (svs.gsfc.nasa.gov/4720): the
               LRO LROC WAC colour mosaic (NASA/GSFC/Arizona State University). NASA, public domain.
  jupiter      PIA07782, Cassini's best maps of Jupiter (NASA/JPL/Space Science Institute), December
               2000. NASA/JPL, public domain.
  mercury, venus, mars, saturn, saturn_ring, uranus, neptune
               Solar System Scope textures (www.solarsystemscope.com/textures), based on NASA imagery
               and elevation data: Creative Commons Attribution 4.0 International.
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

SSS = "https://www.solarsystemscope.com/textures/download/2k_{}.jpg"
SOURCES = {
    "moon": ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/lroc_color_2k.jpg", 2048),
    "jupiter": ("https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia07/pia07782/PIA07782.jpg",
                2048),
    "mars": (SSS.format("mars"), 2048),
    "saturn": (SSS.format("saturn"), 1024),
    "mercury": (SSS.format("mercury"), 1024),
    "venus": (SSS.format("venus_atmosphere"), 1024),
    "uranus": (SSS.format("uranus"), 1024),
    "neptune": (SSS.format("neptune"), 1024),
}
RING = "https://www.solarsystemscope.com/textures/download/2k_saturn_ring_alpha.png"


UA = "AstroProc-build_maps/1.0 (https://github.com/mayersjd/AstroProc; astroplan framing maps)"


def get(url: str, tries: int = 4) -> bytes:
    """The file at url; waits and tries again when the server says too many requests (Wikimedia does)."""
    import time
    import urllib.error
    for i in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(15 * (i + 1))
    raise RuntimeError(url)


def main() -> int:
    from PIL import Image
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "astroplan" / "data" / "maps"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, (url, width) in SOURCES.items():
        im = Image.open(io.BytesIO(get(url))).convert("RGB")
        im = im.resize((width, width // 2), Image.LANCZOS)
        im.save(out / f"{name}.jpg", "JPEG", quality=86, optimize=True)
        print(f"{name}: {im.size[0]} x {im.size[1]} from {url}")
    ring = Image.open(io.BytesIO(get(RING))).convert("RGBA").resize((1024, 16), Image.LANCZOS)
    ring.save(out / "saturn_ring.png", optimize=True)
    print(f"saturn_ring: 1024 x 16 from {RING}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
