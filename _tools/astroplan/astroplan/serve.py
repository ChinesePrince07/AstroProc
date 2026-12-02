"""`astroplan serve`: the live planner behind AstroProc's Planner tab.

One process stays running and answers requests, one JSON object per line on stdin, with one JSON
object per line on stdout (protocol "astroplan/1"). Keeping it running means the catalogue,
the orbit lists and Python itself are loaded once, so a new list takes a fraction of a second.

On start it prints  {"event": "ready", "protocol": "astroplan/1", "version": "..."}.
Requests:           {"id": 7, "op": "...", ...}      answers: {"id": 7, "ok": true, "result": {...},
                                                               "messages": [...]}  or  {"id": 7, "ok": false, "error": "..."}
  hello                          site, gear setups, kinds, orbit-list status, the settings in use
  sky       night, time, kinds, gear, min_alt, limit, offline, set
                                 what's up (sky.json's content + "text" + "images")
  plan      target, start, days, gear, set
                                 one target's nights (plan.json's content + "text" + "images")
  frame     target, night, time, gear (first = the chosen setup), angle, panels, overlap, survey, offline
                                 framing over a colour sky image (frame.json's content + "text" + "images")
  eclipses  start, months        eclipses for the site (with "text" lines)
  names     query, limit         target names starting with / containing the text (for completion)
  update                         download the orbit lists now
  quit
`set` is {"section.key": value} on top of the settings the server was started with. Pictures are
written to a temporary folder (only the last few answers' are kept); "save to library" is the
ordinary `sky` / `plan` commands.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

from . import __version__

PROTOCOL = "astroplan/1"
KEEP = 6                       # answers whose pictures are kept


class _Collector:
    """A Reporter stand-in that keeps messages for the answer instead of printing them."""

    def __init__(self):
        self.messages: list[dict] = []

    def info(self, text):
        self.messages.append({"level": "info", "message": str(text)})

    def warning(self, text, items=None):
        msg = {"level": "warning", "message": str(text)}
        if items:
            msg["items"] = [str(i) for i in items]
        self.messages.append(msg)

    def say(self, text=""):
        pass

    error = warning


class Server:
    def __init__(self, settings: dict, lib: Path, out=None):
        self.base_settings = settings
        self.lib = lib
        self.out = out or sys.stdout
        self.tmp = Path(tempfile.mkdtemp(prefix="astroplan-live-"))
        self.answers: list[Path] = []
        self.names_cache: list[tuple[str, str]] | None = None

    # ------------------------------------------------------------------ plumbing
    def send(self, obj: dict) -> None:
        from astrocore.events import clean
        self.out.write(json.dumps(clean(obj), default=str) + "\n")
        self.out.flush()

    def folder(self, rid) -> Path:
        p = self.tmp / f"answer-{rid}-{dt.datetime.now():%H%M%S%f}"
        p.mkdir(parents=True, exist_ok=True)
        self.answers.append(p)
        while len(self.answers) > KEEP:
            shutil.rmtree(self.answers.pop(0), ignore_errors=True)
        return p

    def settings(self, req: dict) -> dict:
        from .config import check, merge
        s = copy.deepcopy(self.base_settings)
        over: dict = {}
        for key, val in (req.get("set") or {}).items():
            sec, _, name = key.partition(".")
            over.setdefault(sec, {})[name] = val
        if req.get("gear"):
            over.setdefault("gear", {})["use"] = list(req["gear"])
        if req.get("kinds"):
            over.setdefault("sky", {})["kinds"] = list(req["kinds"])
        if req.get("min_alt") is not None:
            over.setdefault("sky", {})["min_altitude_deg"] = float(req["min_alt"])
        if req.get("limit"):
            over.setdefault("sky", {})["limit"] = int(req["limit"])
        if over:
            s = merge(s, over)
        check(s)
        return s

    def run(self, stdin=None) -> int:
        stdin = stdin or sys.stdin
        self.send({"event": "ready", "protocol": PROTOCOL, "version": __version__})
        try:
            for line in stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    req = json.loads(line)
                except ValueError:
                    self.send({"id": None, "ok": False, "error": "not JSON"})
                    continue
                if req.get("op") == "quit":
                    self.send({"id": req.get("id"), "ok": True, "result": {}})
                    break
                self.send(self.handle(req))
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        return 0

    def handle(self, req: dict) -> dict:
        rid, op = req.get("id"), req.get("op")
        rep = _Collector()
        fn = getattr(self, f"op_{op}", None)
        if fn is None:
            return {"id": rid, "ok": False, "error": f"unknown op '{op}'"}
        try:
            res = fn(req, rep)
        except Exception as e:  # noqa: BLE001 - every failure goes back to the GUI
            return {"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(limit=4), "messages": rep.messages}
        if isinstance(res, dict) and res.get("_error"):
            return {"id": rid, "ok": False, "error": res["_error"], "messages": rep.messages}
        return {"id": rid, "ok": True, "op": op, "result": res, "messages": rep.messages}

    # ------------------------------------------------------------------ operations
    def op_hello(self, req, rep) -> dict:
        from . import catalogs as C
        from . import gear as G
        from .config import SKY_KINDS
        s = self.base_settings
        st = C.status(self.lib)
        try:
            gear, gear_error = [g.to_dict() for g in G.setups(dict(s, gear=dict(s["gear"], use=[])))], None
        except G.NoGear as e:
            gear, gear_error = [], str(e)
        return {"protocol": PROTOCOL, "version": __version__, "site": s["site"], "library": str(self.lib),
                "gear": gear, "gear_error": gear_error,
                "gear_use": list(s["gear"]["use"]),
                "gear_source": G.shared_gear(s)[1],
                "kinds": SKY_KINDS, "sky": s["sky"],
                "plan": {k: s["plan"][k] for k in ("days", "min_altitude_deg", "targets")},
                "frame": {k: s["frame"][k] for k in ("angle_deg", "overlap_pct", "panels", "survey")},
                "lists": {k: {"count": v["count"], "age_h": v["age_h"]} for k, v in st.items()}}

    def op_sky(self, req, rep) -> dict:
        from .cli import _tonight
        from .whatsup import run_sky
        s = self.settings(req)
        if float(s["sky"]["eclipse_months"]) > 0:      # live: only this night's eclipse (the Eclipses view has the rest)
            s["sky"]["eclipse_months"] = 1.5 / 30.44
        day = dt.date.fromisoformat(req["night"]) if req.get("night") else _tonight()
        at = dt.time.fromisoformat(req["time"]) if req.get("time") else None
        out = self.folder(req.get("id"))
        r = run_sky(s, day, at, self.lib, out, rep, offline=bool(req.get("offline")))
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = json.loads((out / "sky.json").read_text(encoding="utf-8"))
        res["text"] = (out / "sky.txt").read_text(encoding="utf-8")
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        res["dark"] = _dark_window(s, day)
        return res

    def op_plan(self, req, rep) -> dict:
        from . import targets as T
        from .plan import run_plan
        s = self.settings(req)
        try:
            t = T.resolve(req.get("target", ""))
        except T.UnknownTarget as e:
            return {"_error": str(e)}
        start = dt.date.fromisoformat(req["start"]) if req.get("start") else dt.date.today()
        days = int(req.get("days") or s["plan"]["days"])
        out = self.folder(req.get("id"))
        cache = self.lib / "_calibration" / "astroplan" / "horizons"
        offline = (lambda p, t_: (None, "Horizons not reachable (offline)")) if req.get("offline") else None
        r = run_plan(t, start, days, s, out, rep, cache, fetch=offline, lib=self.lib)
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = json.loads((out / "plan.json").read_text(encoding="utf-8"))
        res["text"] = (out / "plan.txt").read_text(encoding="utf-8")
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        return res

    def op_frame(self, req, rep) -> dict:
        from . import targets as T
        from .cli import _tonight
        from .framing import run_frame
        sets = dict(req.get("set") or {})
        for key, name in (("angle", "angle_deg"), ("panels", "panels"), ("overlap", "overlap_pct"), ("survey", "survey")):
            if req.get(key) is not None:
                sets[f"frame.{name}"] = req[key]
        s = self.settings(dict(req, set=sets))
        try:
            t = T.resolve(req.get("target", ""))
        except T.UnknownTarget as e:
            return {"_error": str(e)}
        day = dt.date.fromisoformat(req["night"]) if req.get("night") else _tonight()
        at = dt.time.fromisoformat(req["time"]) if req.get("time") else None
        out = self.folder(req.get("id"))
        first = (req.get("gear") or [None])[0]
        r = run_frame(t, day, at, s, out, rep, self.lib, offline=bool(req.get("offline")), setup_name=first)
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = dict(r["result"])
        res["text"] = "\n".join(r["text"])
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        return res

    def op_eclipses(self, req, rep) -> dict:
        from . import eclipses as E
        from .sky import tzinfo_for
        from .whatsup import upcoming_eclipses
        s = self.settings(req)
        tzi = tzinfo_for(s["site"].get("timezone", "local"))
        d0 = dt.date.fromisoformat(req["start"]) if req.get("start") else dt.date.today()
        start = dt.datetime(d0.year, d0.month, d0.day, tzinfo=tzi)
        ecl = upcoming_eclipses(s, start, float(req.get("months") or 24), self.lib, rep, bool(req.get("offline")))
        out = self.folder(req.get("id"))
        items = []
        for e in ecl:
            img = E.chart(out / f"eclipse_{e['greatest']:%Y%m%d}_{e['kind']}.png", e, tzi) if e.get("visible") else None
            items.append(dict(E.jsonable(e, tzi), text=E.describe(e, tzi), image=img))
        return {"eclipses": items}

    def op_names(self, req, rep) -> dict:
        q = " ".join(str(req.get("query", "")).lower().split())
        names = self._names()
        starts = [n for n, low in names if low.startswith(q)]
        inside = [n for n, low in names if q in low and not low.startswith(q)]
        return {"names": (starts + inside)[:int(req.get("limit") or 30)]}

    def op_update(self, req, rep) -> dict:
        from . import catalogs as C
        res = C.update(self.lib, self.base_settings["catalogs"], rep, force=True)
        self.names_cache = None
        return {k: {"count": v["count"], "updated": v["updated"], "error": v["error"]} for k, v in res.items()}

    def _names(self) -> list[tuple[str, str]]:
        if self.names_cache is None:
            from astrocore import skycat

            from . import catalogs as C
            from .sky import PLANETS
            names = list(PLANETS) + ["Moon", "Pluto", "Ceres"]
            for o in skycat.catalogue():
                if o.messier:
                    names.append(f"M {o.messier}" + (f" {o.common[0]}" if o.common else ""))
                elif o.common:
                    names.append(f"{o.name} {o.common[0]}")
            for kind in ("comet", "asteroid"):
                b = C.load(self.lib, kind)
                if b is not None:
                    names += b.designations if kind == "comet" else b.names[:3000]
            seen, out = set(), []
            for n in names:
                if n not in seen:
                    seen.add(n)
                    out.append((n, n.lower()))
            self.names_cache = out
        return self.names_cache


def _dark_window(s: dict, day: dt.date) -> dict:
    """Sunset, dusk, dawn and sunrise (local ISO times) for the night, for the GUI's time slider."""
    from .sky import sun_alt, tzinfo_for
    tzi = tzinfo_for(s["site"].get("timezone", "local"))
    lat, lon = float(s["site"]["latitude"]), float(s["site"]["longitude"])
    t0 = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=tzi)
    ts = [t0 + dt.timedelta(minutes=5 * k) for k in range(288)]
    alts = [sun_alt(t, lat, lon) for t in ts]

    def first(cond):
        return next((ts[k].isoformat() for k in range(1, len(ts)) if cond(alts[k - 1], alts[k])), None)
    return {"sunset": first(lambda a, b: a > -0.8 >= b), "dusk": first(lambda a, b: a > -18 >= b),
            "dawn": first(lambda a, b: a <= -18 < b), "sunrise": first(lambda a, b: a <= -0.8 < b)}
