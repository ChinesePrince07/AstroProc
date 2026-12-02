"""Comet and asteroid orbit lists from JPL's Small-Body Database, kept up to date.

`astroplan update` (and `sky`, when its copy is more than catalogs.refresh_hours old) asks the
SBDB Query API (https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html) for

* every comet with a total-magnitude law (M1, K1) and perihelion inside catalogs.comet_max_q_au;
* every asteroid and dwarf planet brighter than catalogs.asteroid_max_h (absolute magnitude H),

and keeps the answer in <library>\\_processed\\_calibration\\astroplan\\orbits\\. A comet announced
this week is in the next update. Without the internet the last copy is used (and the sky list
says how old it is); with none at all, comets and asteroids are left out.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from astrocore.values import to_float as _to_float

API = "https://ssd-api.jpl.nasa.gov/sbdb_query.api"
FILES = {"comets": "comets.json", "asteroids": "asteroids.json"}
COMET_FIELDS = ["full_name", "pdes", "name", "prefix", "epoch", "e", "q", "i", "om", "w", "tp", "M1", "K1"]
ASTEROID_FIELDS = ["full_name", "pdes", "name", "epoch", "e", "a", "q", "i", "om", "w", "ma", "H", "G"]


def queries(cs: dict) -> dict:
    """The two SBDB queries (URL parameters)."""
    return {
        "comets": {"fields": ",".join(COMET_FIELDS), "sb-kind": "c", "sb-xfrag": "1",
                   "sb-cdata": json.dumps({"AND": [f"q|LT|{float(cs['comet_max_q_au'])}", "M1|DF"]},
                                          separators=(",", ":"))},
        "asteroids": {"fields": ",".join(ASTEROID_FIELDS), "sb-kind": "a",
                      "sb-cdata": json.dumps({"AND": [f"H|LT|{float(cs['asteroid_max_h'])}"]}, separators=(",", ":"))},
    }


def _fetch(params: dict, timeout_s: float) -> tuple[dict | None, str | None]:
    import urllib.parse
    import urllib.request
    url = API + "?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "astroplan (astrophotography planner)"})
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 - offline, blocked, server error
        return None, f"JPL SBDB not reachable ({type(e).__name__}: {e})"
    if not isinstance(body, dict) or "data" not in body or "fields" not in body:
        msg = body.get("message") if isinstance(body, dict) else None
        return None, f"JPL SBDB answer not understood{': ' + str(msg) if msg else ''}"
    return body, None


def cache_dir(lib: Path) -> Path:
    return lib / "_calibration" / "astroplan" / "orbits"


def status(lib: Path) -> dict:
    """{"comets": {"fetched": datetime|None, "count": n, "age_h": float|None}, "asteroids": ...}"""
    out = {}
    for kind, name in FILES.items():
        p = cache_dir(lib) / name
        d = {"fetched": None, "count": 0, "age_h": None, "path": str(p)}
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            f = dt.datetime.fromisoformat(j["fetched"])
            d.update(fetched=f, count=len(j["data"]),
                     age_h=(dt.datetime.now(dt.timezone.utc) - f).total_seconds() / 3600)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        out[kind] = d
    return out


def update(lib: Path, cs: dict, rep=None, force: bool = False, fetch=None) -> dict:
    """Download the lists that are missing or older than cs['refresh_hours'] (all with force).
    Returns {"comets": {"updated": bool, "count", "error"}, ...}."""
    st = status(lib)
    res = {}
    for kind, params in queries(cs).items():
        cur = st[kind]
        fresh = cur["age_h"] is not None and cur["age_h"] < float(cs["refresh_hours"])
        if fresh and not force:
            res[kind] = {"updated": False, "count": cur["count"], "error": None, "age_h": cur["age_h"]}
            continue
        if rep:
            rep.info(f"downloading the {kind} list from JPL's Small-Body Database ...")
        body, err = (fetch or _fetch)(params, float(cs["timeout_s"]))
        if err and "HTTP Error 400" in err:                    # a field the API doesn't know: the bare minimum
            core = [f for f in params["fields"].split(",") if f not in ("name", "prefix")]
            body, err = (fetch or _fetch)(dict(params, fields=",".join(core)), float(cs["timeout_s"]))
        if err:
            res[kind] = {"updated": False, "count": cur["count"], "error": err, "age_h": cur["age_h"]}
            if rep:
                rep.warning(f"{err}; " + (f"using the copy from {cur['age_h']:.0f} h ago" if cur["fetched"]
                                         else f"no {kind} list yet, so {kind} are left out"))
            continue
        p = cache_dir(lib) / FILES[kind]
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {"fetched": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "source": API,
               "query": params, "fields": body["fields"], "data": body["data"]}
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        tmp.replace(p)
        res[kind] = {"updated": True, "count": len(body["data"]), "error": None, "age_h": 0.0}
        if rep:
            rep.info(f"{kind}: {len(body['data'])} in the list")
    return res


# --------------------------------------------------------------------------- reading the lists

_num = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


@dataclass
class Bodies:
    """A list of small bodies as arrays, ready for orbits.conic_position."""
    kind: str                   # "comet" | "asteroid"
    names: list[str]            # "C/2023 A3 (Tsuchinshan-ATLAS)", "4 Vesta"
    designations: list[str]     # what targets.resolve()/Horizons understand: "C/2023 A3", "12P", "4"
    q: np.ndarray
    e: np.ndarray
    i: np.ndarray
    om: np.ndarray
    w: np.ndarray
    tp: np.ndarray
    epoch: np.ndarray
    mag1: np.ndarray            # comets: M1; asteroids: H
    mag2: np.ndarray            # comets: K1; asteroids: G

    def __len__(self):
        return len(self.names)

    def find(self, text: str) -> int | None:
        """Index of the body a name refers to ("C/2023 A3", "12P", "4 Vesta", "Vesta", "4")."""
        key = " ".join(text.lower().replace("(", " ").replace(")", " ").split())
        for k, (_n, d) in enumerate(zip(self.names, self.designations, strict=True)):
            if key == d.lower():
                return k
        for k, n in enumerate(self.names):
            nk = " ".join(n.lower().replace("(", " ").replace(")", " ").split())
            if key == nk or nk.startswith(key + " ") or (len(key) > 3 and f" {key} " in f" {nk} "):
                return k
        return None


def load(lib: Path, kind: str) -> Bodies | None:
    p = cache_dir(lib) / FILES[kind + "s"]
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return parse(kind, j["fields"], j["data"])


def parse(kind: str, fields: list[str], data: list[list]) -> Bodies:
    ix = {f: k for k, f in enumerate(fields)}

    def col(name):
        k = ix.get(name)
        return np.array([_num(r[k]) if k is not None else float("nan") for r in data], float)
    names, desig = [], []
    from astrocore import horizons
    for r in data:
        full = str(r[ix["full_name"]] or "").strip() if "full_name" in ix else ""
        pdes = str(r[ix["pdes"]] or "").strip() if "pdes" in ix else ""
        names.append(" ".join(full.split()) or pdes)
        if kind == "comet":
            d = horizons.designation_from_name(full) or horizons.designation_from_name(pdes)
            if not d and pdes:
                pre = str(r[ix["prefix"]] or "").strip() if "prefix" in ix else ""
                d = f"{pre}/{pdes}" if pre and not pdes[:1].isdigit() else pdes
            desig.append(d or names[-1])
        else:
            desig.append(pdes or names[-1])
    e, q = col("e"), col("q")
    if kind == "comet":
        tp, epoch = col("tp"), col("epoch")
        m1, m2 = col("M1"), col("K1")
    else:
        a, ma, epoch = col("a"), col("ma"), col("epoch")
        q = np.where(np.isfinite(q), q, a * (1 - e))
        from .orbits import elements_tp
        tp = elements_tp(a, e, ma, epoch)
        m1, m2 = col("H"), col("G")
    return Bodies(kind, names, desig, q, e, col("i"), col("om"), col("w"), tp, epoch, m1, m2)


def observe(b: Bodies, j: float, idx=None) -> dict:
    """Geocentric RA/Dec, r, delta, elong, phase, magnitude of bodies (all, or idx) at JD j."""
    from . import orbits as O
    sel = slice(None) if idx is None else idx
    q, e, i, om, w, tp = b.q[sel], b.e[sel], b.i[sel], b.om[sel], b.w[sel], b.tp[sel]
    o = O.observe(lambda t: O.conic_position(q, e, i, om, w, tp, t), np.full(np.shape(q), j))
    if b.kind == "comet":
        o["mag"] = O.comet_mag(b.mag1[sel], b.mag2[sel], o["r"], o["delta"])
    else:
        o["mag"] = O.hg_mag(b.mag1[sel], b.mag2[sel], o["r"], o["delta"], o["phase"])
    o["age_days"] = np.abs(j - b.epoch[sel])
    return o


def position_fn(b: Bodies, k: int):
    """For orbits.rows(): one body's observe() at an array of JDs."""
    from . import orbits as O

    def fn(js):
        js = np.asarray(js, float)
        o = O.observe(lambda t: O.conic_position(b.q[k], b.e[k], b.i[k], b.om[k], b.w[k], b.tp[k], t), js)
        if b.kind == "comet":
            o["mag"] = O.comet_mag(b.mag1[k], b.mag2[k], o["r"], o["delta"])
        else:
            o["mag"] = O.hg_mag(b.mag1[k], b.mag2[k], o["r"], o["delta"], o["phase"])
        return o
    return fn


def sanity(b: Bodies) -> np.ndarray:
    """Bodies with usable elements."""
    ok = np.isfinite(b.q) & np.isfinite(b.e) & np.isfinite(b.i) & np.isfinite(b.om) & np.isfinite(b.w) \
        & np.isfinite(b.tp) & np.isfinite(b.mag1) & (b.q > 0) & (b.e >= 0)
    return ok & ~((b.e < 1) & (b.q / np.maximum(1 - b.e, 1e-12) > 1e5))

