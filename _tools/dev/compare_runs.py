#!/usr/bin/env python3
"""Prove that a change leaves the tools' results exactly as they were.

Runs a tool at two versions of the code and compares what each wrote, byte for byte where it can:
image pixels exactly, JSON / CSV / text after taking out what changes from run to run anyway (when
it ran, how long it took, the run's own folder names and paths, and, unless asked, tool versions),
the `--json` event stream and the `--help` / `info` text. Anything else must be equal byte for byte.

    python dev/compare_runs.py samples --a main                        # main against your working tree
    python dev/compare_runs.py samples --a main --b feat/x --only planetproc
    python dev/compare_runs.py run --a main --tool deepskyproc --library D:\\Astrophotography -- --only "M 42"
    python dev/compare_runs.py check --a main cometproc/tests/synthetic_check.py
    python dev/compare_runs.py cli --a main                            # --help and info of every tool
    python dev/compare_runs.py trees OLD_FOLDER NEW_FOLDER             # two folders you made yourself

--a and --b are anything git understands (a branch, a tag, a commit); leave --b out, or give "." for
the working tree as it is, uncommitted changes included. Each version is checked out into a
temporary git worktree and run with the tools' own .venv from this checkout, one worker, the sample
gear and site files (or --gear / --site), so only the code differs.

`run` uses your library in place: its `_processed` folder is renamed to `_processed.compare-hold`
for the two runs and put back afterwards (also after an error or Ctrl+C), so the runs start from
nothing and your results are untouched. Nothing else in the library is written.

`check` runs a test script with `--keep DIR` at both versions and compares the folders it kept
(scripts that support `--keep`: the synthetic checks of cometproc, planetproc, solarproc, lunarproc
and eclipseproc, and eclipseproc's gear, HDR, phase-composite, timelapse, annular and lunar checks).

Exit code: 0 identical, 1 differences, 2 a run failed or the input was wrong. --report FILE also
writes the full comparison as JSON. The comparison rules are in normalise() and VOLATILE_KEYS below:
change them only on purpose, and say so in the pull request.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
REPO = TOOLS_DIR.parent
SAMPLE_TOOLS = ["deepskyproc", "planetproc", "solarproc", "lunarproc"]
ALL_TOOLS = ["astroplan", "cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc"]
HOLD = "_processed.compare-hold"

# Keys whose values differ between two runs of the same code: left out of every JSON and CSV
# comparison (matched on the last part of the key). Data keys are never listed here: a night's date
# or an exposure time must match.
VOLATILE_KEYS = {"elapsed", "elapsed_s", "extract_s", "stack_s", "seconds", "took_s", "runtime_s", "started", "finished",
                 "start_time", "end_time", "written", "written_at", "created", "created_at", "updated", "mtime",
                 "time_s", "wall_s", "cpu_s", "pid", "host", "hostname", "python", "platform", "run_id",
                 "stage_seconds", "timings"}
VERSION_KEYS = {"version", "tool_version", "versions", "astrocore", "astrocore_version"}
# a run's stamp in folder and file names: *_processed-20261118-2130_v0.1.0, *-20261118-2130-2,
# and astroplan's plan folders: plan-2026-12-10_20261203-1709_v1.0.0
STAMP = re.compile(r"(_processed|_run|_plan)?[-_]20\d{6}-\d{4,6}(-\d+)?(_v\d+(\.\d+){1,3}\w*)?")
# a test's own temporary folder (tempfile.mkdtemp / TemporaryDirectory): /tmp/tmpab12cd34, ...\Temp\tmpab12cd34
TMPDIR = re.compile(re.escape(tempfile.gettempdir()).replace("\\\\", r"[\\/]+") + r"[\\/]+tmp[a-z0-9_]{6,12}", re.I)
# a cache key in a file name (calibration masters, caches): 12 hex digits made from the inputs' paths,
# sizes and times. A test that builds its library afresh in a new temporary folder gets new keys every
# run, so they are taken out; the files they name are still compared.
CACHE_KEY = re.compile(r"_[0-9a-f]{12}(?=(_mask)?\.(npy|npz|json|fits|tif)\b)")
VERSION = re.compile(r"\bv?\d+\.\d+\.\d+(?:[.\w-]*)?\b")
IMAGE = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}
ARRAYS = {".npy", ".npz"}
FITS = {".fits", ".fit", ".fts"}
SKIP_NAMES = {"log.txt"}
SKIP_SUFFIX = {".log"}
# what an online service answered when it failed ("vizier.cfa.harvard.edu: IncompleteRead(...)"):
# the reason changes from one try to the next, so only that it failed, and where, is compared
ONLINE_ERROR = re.compile(r"\b((?:[a-z0-9-]+\.)+(?:edu|org|net|gov|com|fr|de|uk|in|jp|cn|au|eu|io)): [^;\n\"']*")
# caches of answers from online services (JPL Horizons, Gaia, sky surveys): they hold the service's
# own time stamps, so they are not compared; what the tools made from them is.
CACHE_DIRS = {"horizons", "gaia", "skyimage", "skyview", "hips2fits", "sbdb", "helioviewer"}


# ----------------------------------------------------------------------------------- normalising
class Norm:
    """What to take out of strings: the run's own folders, the current time, versions."""

    def __init__(self, roots: dict[str, str], versions: bool, now: dt.datetime | None = None):
        # longest first, so a library inside a worktree is replaced as the library
        self.roots = sorted(((str(Path(p)), tag) for p, tag in roots.items() if p), key=lambda x: -len(x[0]))
        self.versions = versions
        self.now = now or dt.datetime.now(dt.timezone.utc)

    def text(self, s: str) -> str:
        for p, tag in self.roots:
            for form in {p, p.replace("\\", "/"), p.replace("/", "\\"), p.replace("\\", "\\\\")}:
                s = s.replace(form, tag)
        s = TMPDIR.sub("<tmpdir>", s)
        s = STAMP.sub(lambda m: (m.group(1) or "") + "-<stamp>", s)
        s = CACHE_KEY.sub("_<key>", s)
        s = self._times(s)
        s = ONLINE_ERROR.sub(r"\1: <online error>", s)
        if not self.versions:
            s = VERSION.sub("<version>", s)
        return s

    def _times(self, s: str) -> str:
        """Timestamps within two days of now are the run's own: replaced. Older ones are data."""
        def iso(m):
            try:
                t = dt.datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
            except ValueError:
                return m.group(0)
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
            return "<now>" if abs((t - self.now).total_seconds()) < 2 * 86400 else m.group(0)
        s = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?", iso, s)
        today = {(self.now + dt.timedelta(days=d)).strftime(f) for d in (-1, 0, 1) for f in ("%Y%m%d", "%Y-%m-%d")}
        for d in today:
            s = re.sub(rf"\b{d}[-_ ]?\d{{4,6}}\b", "<now>", s)
        return s

    def value(self, v, key: str = ""):
        k = key.rsplit(".", 1)[-1].lower()
        if k in VOLATILE_KEYS or (not self.versions and k in VERSION_KEYS):
            return "<volatile>"
        if isinstance(v, dict):
            return {self.text(str(kk)): self.value(vv, str(kk)) for kk, vv in v.items()}
        if isinstance(v, list):
            return [self.value(x, key) for x in v]
        if isinstance(v, str):
            return self.text(v)
        if isinstance(v, (int, float)) and k.endswith(("_epoch", "timestamp")) and abs(v - self.now.timestamp()) < 2 * 86400:
            return "<now>"
        return v


def normalise(path: Path, norm: Norm):
    """A file's content made comparable, by its type. ('pixels', arrays) / ('json', obj) / ('text', str) /
    ('bytes', bytes)."""
    suf = path.suffix.lower()
    if suf in IMAGE:
        return "pixels", _read_image(path)
    if suf in ARRAYS:
        import numpy as np
        if suf == ".npy":
            return "pixels", {"": np.load(path, allow_pickle=False)}
        with np.load(path, allow_pickle=False) as z:
            return "pixels", {k: z[k] for k in z.files}
    if suf in FITS:
        return "fits", _read_fits(path, norm)
    raw = path.read_bytes()
    if suf in (".json", ".geojson"):
        try:
            return "json", norm.value(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            pass
    if suf == ".jsonl":
        return "json", [norm.value(json.loads(ln)) for ln in raw.decode("utf-8").splitlines() if ln.strip()]
    if suf in (".csv", ".tsv"):
        return "json", _read_csv(raw.decode("utf-8-sig"), "\t" if suf == ".tsv" else ",", norm)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "bytes", raw
    if b"\0" in raw[:4096]:
        return "bytes", raw
    text = text.replace("\r\n", "\n")
    if suf == ".wcs":       # ASTAP's solution: its COMMENT lines echo the command line and the solve time
        text = "\n".join(ln for ln in text.split("\n") if not ln.startswith(("COMMENT", "HISTORY")))
    return "text", norm.text(text)


def _read_image(path: Path):
    import numpy as np
    try:
        import cv2
        a = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if a is not None:
            return {"": a}
    except ImportError:
        pass
    from PIL import Image
    with Image.open(path) as im:
        frames = {}
        i = 0
        while True:
            frames[str(i)] = np.asarray(im)
            i += 1
            try:
                im.seek(i)
            except EOFError:
                break
        return frames


def _read_fits(path: Path, norm: Norm):
    raw = path.read_bytes()
    cards, i = [], 0
    while i + 80 <= len(raw):
        card = raw[i:i + 80].decode("latin1")
        i += 80
        key = card[:8].strip()
        if key == "END":
            i = ((i + 2879) // 2880) * 2880
            break
        if key in ("DATE", "DATE-MAP", "CREATOR", "SWCREATE", "PROGRAM", "HISTORY", "CHECKSUM", "DATASUM") \
                and not key.startswith("DATE-OBS"):
            continue
        cards.append(norm.text(card.rstrip()))
    return {"header": cards, "data": raw[i:]}


def _read_csv(text: str, sep: str, norm: Norm):
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    if not rows:
        return []
    head = rows[0]
    out = [[norm.text(h) for h in head]]
    for r in rows[1:]:
        out.append([("<volatile>" if j < len(head) and (head[j].lower() in VOLATILE_KEYS or
                     (not norm.versions and head[j].lower() in VERSION_KEYS)) else norm.text(c))
                    for j, c in enumerate(r)])
    return out


def same(ka, a, kb, b) -> tuple[bool, str]:
    """(equal, how they differ)."""
    if ka != kb:
        return False, f"different kinds ({ka} / {kb})"
    if ka == "pixels":
        import numpy as np
        if a.keys() != b.keys():
            return False, f"different arrays ({sorted(a)} / {sorted(b)})"
        for k in a:
            x, y = a[k], b[k]
            if x.shape != y.shape or x.dtype != y.dtype:
                return False, f"{k or 'image'}: shape/type {x.shape} {x.dtype} / {y.shape} {y.dtype}"
            if not np.array_equal(x, y, equal_nan=x.dtype.kind == "f"):
                d = np.abs(x.astype(np.float64) - y.astype(np.float64))
                n = int(np.count_nonzero(np.nan_to_num(d, nan=1.0)))
                return False, f"{k or 'image'}: {n} of {x.size} values differ (largest {np.nanmax(d):.6g})"
        return True, ""
    if ka == "fits":
        if a["header"] != b["header"]:
            diff = [f"{x!r} / {y!r}" for x, y in zip(a["header"], b["header"], strict=False) if x != y][:3]
            return False, "header: " + "; ".join(diff or ["different number of cards"])
        return (a["data"] == b["data"]), ("" if a["data"] == b["data"] else "data differs")
    if a == b:
        return True, ""
    if ka == "json":
        return False, _first_json_diff(a, b)
    if ka == "text":
        la, lb = a.splitlines(), b.splitlines()
        for n, (x, y) in enumerate(zip(la, lb, strict=False), 1):
            if x != y:
                return False, f"line {n}: {x[:120]!r} / {y[:120]!r}"
        return False, f"{len(la)} / {len(lb)} lines"
    return False, f"{len(a)} / {len(b)} bytes"


def _first_json_diff(a, b, where="") -> str:
    if type(a) is not type(b):
        return f"{where or '(top)'}: {str(a)[:80]!r} / {str(b)[:80]!r}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                return f"{where}.{k}: only in {'new' if k not in a else 'old'}"
            if a[k] != b[k]:
                return _first_json_diff(a[k], b[k], f"{where}.{k}")
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{where or '(top)'}: {len(a)} / {len(b)} items"
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            if x != y:
                return _first_json_diff(x, y, f"{where}[{i}]")
    if isinstance(a, str) and isinstance(b, str):
        i = next((n for n, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
        lo = max(0, i - 30)
        return f"{where or '(top)'}: ...{a[lo:i + 50]!r} / ...{b[lo:i + 50]!r}"
    return f"{where or '(top)'}: {str(a)[:80]!r} / {str(b)[:80]!r}"


# ----------------------------------------------------------------------------------- comparing
def key_of(rel: str, norm: Norm) -> str:
    return norm.text(rel.replace("\\", "/"))


def compare_trees(old: Path, new: Path, norm_old: Norm, norm_new: Norm, skip_logs: bool = True) -> dict:
    """Pair the files of two folders by path (run stamps taken out) and compare each pair."""
    def files(root: Path, norm: Norm):
        out: dict[str, list[Path]] = {}
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            if skip_logs and (p.name in SKIP_NAMES or p.suffix.lower() in SKIP_SUFFIX):
                continue
            if CACHE_DIRS & {part.lower() for part in p.relative_to(root).parts[:-1]}:
                continue
            out.setdefault(key_of(p.relative_to(root).as_posix(), norm), []).append(p)
        return out
    fa, fb = files(old, norm_old), files(new, norm_new)
    res = {"identical": [], "differ": [], "only_old": sorted(set(fa) - set(fb)), "only_new": sorted(set(fb) - set(fa))}
    for k in sorted(set(fa) & set(fb)):
        pa, pb = fa[k], fb[k]
        if len(pa) != len(pb):
            res["differ"].append({"file": k, "how": f"{len(pa)} / {len(pb)} files with this name"})
            continue
        for ok, how in _pair(pa, pb, norm_old, norm_new):
            (res["identical"].append(k) if ok else res["differ"].append({"file": k, "how": how}))
    return res


def _pair(pa: list[Path], pb: list[Path], norm_old: Norm, norm_new: Norm) -> list[tuple[bool, str]]:
    """Compare files that share a name after the stamps are taken out. In the order they were written
    first; when that pairs some differently (two runs of one capture with the same stamp can sort
    either way), each old file is matched with a new one that is the same, if there is one."""
    na = [normalise(x, norm_old) for x in pa]
    nb = [normalise(y, norm_new) for y in pb]
    ordered = [same(*a, *b) for a, b in zip(na, nb, strict=True)]
    if len(pa) == 1 or all(ok for ok, _ in ordered):
        return ordered
    free = list(range(len(nb)))
    matched = []
    for a in na:
        j = next((j for j in free if same(*a, *nb[j])[0]), None)
        if j is None:
            return ordered                          # no matching that makes them all the same
        free.remove(j)
        matched.append((True, ""))
    return matched


# how long a step took, inside a message: "done in 2s", "took 1.5 min", "(3 s)"
TOOK = re.compile(r"\b(done|finished|took|ran|in) \d+(\.\d+)? ?(ms|s|sec|min|m)\b|(\()\d+(\.\d+)? ?(ms|s|sec|min)(\))")


def compare_streams(name: str, a: str, b: str, norm_a: Norm, norm_b: Norm) -> dict:
    """Two outputs of a command (event lines, --help text): equal after normalising?

    `progress` events are left out: how many there are and their counts depend on how fast the
    machine is (they are sent at most every so often). Every other event must match, in order."""
    def event(obj, norm: Norm):
        if isinstance(obj, dict) and obj.get("event") == "progress":
            return None
        v = norm.value(obj)
        if isinstance(v, dict) and isinstance(v.get("message"), str):
            v["message"] = TOOK.sub(lambda m: f"{m.group(1)} <time>" if m.group(1) else "(<time>)", v["message"])
        return v

    def parse(s: str, norm: Norm):
        lines = []
        for ln in s.replace("\r\n", "\n").splitlines():
            ln = ln.strip()
            for start in ("{", "@ {"):
                if ln.startswith(start):
                    try:
                        e = event(json.loads(ln[len(start) - 1:]), norm)
                    except ValueError:
                        break
                    if e is not None:
                        lines.append(e)
                    break
            else:
                lines.append(norm.text(ln))
        return lines
    pa, pb = parse(a, norm_a), parse(b, norm_b)
    if pa == pb:
        return {"identical": [name], "differ": [], "only_old": [], "only_new": []}
    return {"identical": [], "differ": [{"file": name, "how": _first_json_diff(pa, pb)}], "only_old": [], "only_new": []}


def merge(results: list[dict]) -> dict:
    out = {"identical": [], "differ": [], "only_old": [], "only_new": [], "failed": [], "unstable": []}
    for r in results:
        for k in out:
            out[k] += r.get(k, [])
    return out


def report(res: dict, path: str | None) -> int:
    n_same, n_diff = len(res["identical"]), len(res["differ"])
    print(f"\n{n_same} identical, {n_diff} differ, {len(res['only_old'])} only in the old run, "
          f"{len(res['only_new'])} only in the new run, {len(res['failed'])} runs failed")
    for d in res["differ"][:60]:
        print(f"  DIFFERS  {d['file']}: {d['how']}")
    for f in res["only_old"][:30]:
        print(f"  ONLY OLD {f}")
    for f in res["only_new"][:30]:
        print(f"  ONLY NEW {f}")
    for f in res["failed"]:
        print(f"  FAILED   {f}")
    if res.get("unstable"):
        print(f"  {len(res['unstable'])} files differ between two runs of the OLD version, so they can't prove "
              "anything and were not compared (UNSTABLE):")
        for f in res["unstable"][:30]:
            print(f"  UNSTABLE {f}")
    if path:
        Path(path).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
        print(f"report: {path}")
    if res["failed"]:
        return 2
    if n_diff or res["only_old"] or res["only_new"]:
        return 1
    print(("IDENTICAL apart from the UNSTABLE files" if res.get("unstable") else "IDENTICAL") if n_same
          else "nothing compared")
    return 0 if n_same else 2


# ----------------------------------------------------------------------------------- running
def venv_python(tool: str) -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = TOOLS_DIR / tool / rel
        if p.is_file():
            return str(p)
    return sys.executable


class Checkout:
    """One version of the code: a temporary git worktree, or this checkout itself for '.'."""

    def __init__(self, ref: str, tmp: Path, label: str):
        self.ref, self.label = ref, label
        if ref in (".", "", None):
            self.root, self.temp = REPO, False
        else:
            self.root, self.temp = tmp / f"code-{label}", True
            subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", "-q", str(self.root), ref],
                           check=True)
        self.tools = self.root / "_tools"
        self.sha = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--short", "HEAD"],
                                  capture_output=True, text=True).stdout.strip() + ("" if self.temp else "+working tree")

    def close(self):
        if self.temp:
            subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(self.root)],
                           capture_output=True)

    def env(self, gear: Path, site: Path) -> dict:
        return dict(os.environ, ASTROCORE_PATH=str(self.tools / "astrocore"), ASTRO_GEAR=str(gear),
                    ASTRO_SITE=str(site), PYTHONUTF8="1", PYTHONHASHSEED="0", QT_QPA_PLATFORM="offscreen")

    def run(self, tool: str, args: list[str], gear: Path, site: Path, timeout: int) -> tuple[int, str, str]:
        p = subprocess.run([venv_python(tool), "-m", tool, *args], cwd=self.tools / tool, env=self.env(gear, site),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout, p.stderr


def takes_workers(co: Checkout, tool: str, gear: Path, site: Path) -> bool:
    code, out, _ = co.run(tool, ["run", "--help"], gear, site, 120)
    return code == 0 and "--workers" in out


GEAR_SITE: dict[str, str] = {}


def norm_for(co: Checkout, lib: Path | None, tmp: Path, versions: bool) -> Norm:
    roots = {str(co.root): "<repo>", str(co.tools): "<tools>", str(tmp): "<tmp>", **GEAR_SITE}
    if lib:
        roots[str(lib)] = "<library>"
    return Norm(roots, versions)


def run_tool_pair(cos, tool, lib_for, extra, gear, site, timeout, keep, versions, tmp) -> dict:
    """Run one tool at both versions on a library and compare _processed and the events."""
    results, outs, norms = [], {}, {}
    for co in cos:
        lib = lib_for(co)
        processed = lib / "_processed"
        hold = lib / HOLD
        if hold.exists():
            raise SystemExit(f"{hold} is there from an earlier comparison that stopped: put it back as "
                             f"_processed (or remove it) first")
        if processed.exists():
            processed.rename(hold)
        try:
            args = ["run", "--root", str(lib), "--json", *extra]
            if takes_workers(co, tool, gear, site) and "--workers" not in extra:
                args += ["--workers", "1"]
            print(f"  {tool} at {co.label} ({co.sha}) ...", flush=True)
            code, out, err = co.run(tool, args, gear, site, timeout)
            dest = keep / co.label / tool
            dest.parent.mkdir(parents=True, exist_ok=True)
            if processed.exists():
                shutil.move(str(processed), str(dest))
            else:
                dest.mkdir(parents=True, exist_ok=True)
            (keep / co.label / f"{tool}.events.txt").write_text(out, encoding="utf-8")
            (keep / co.label / f"{tool}.stderr.txt").write_text(err, encoding="utf-8")
            if code != 0:
                results.append({"failed": [f"{tool} at {co.label}: exit {code}: {err.strip()[-300:]}"]})
            outs[co.label] = (dest, out)
            norms[co.label] = norm_for(co, lib, tmp, versions)
        finally:
            if hold.exists():
                if processed.exists():
                    shutil.rmtree(processed)
                hold.rename(processed)
    (da, ea), (db, eb) = outs["old"], outs["new"]
    r = compare_trees(da, db, norms["old"], norms["new"])
    r["identical"] = [f"{tool}/{x}" for x in r["identical"]]
    r["differ"] = [{**d, "file": f"{tool}/{d['file']}"} for d in r["differ"]]
    r["only_old"] = [f"{tool}/{x}" for x in r["only_old"]]
    r["only_new"] = [f"{tool}/{x}" for x in r["only_new"]]
    results += [r, compare_streams(f"{tool} --json events", ea, eb, norms["old"], norms["new"])]
    return merge(results)


def cli_pair(cos, tools, gear, site, versions, tmp) -> dict:
    results = []
    for tool in tools:
        for args in (["--help"], ["run", "--help"], ["info"]):
            outs = {}
            for co in cos:
                if not (co.tools / tool).is_dir():
                    outs[co.label] = (1, "", f"no {tool} folder")
                    continue
                outs[co.label] = co.run(tool, args, gear, site, 180)
            (ca, oa, _), (cb, ob, _) = outs["old"], outs["new"]
            name = f"{tool} {' '.join(args)}"
            if ca != cb:
                results.append({"differ": [{"file": name, "how": f"exit {ca} / {cb}"}]})
                continue
            results.append(compare_streams(name, oa, ob, norm_for(cos[0], None, tmp, versions),
                                           norm_for(cos[1], None, tmp, versions)))
    return merge(results)


def run_check(a, cos, keep, gear, site, tmp) -> dict:
    """A test script with --keep at both versions. The old version runs twice: what differs between
    those two runs is not reproducible (several workers adding up in whatever order they finish, say)
    and is reported as UNSTABLE instead of being compared."""
    tool = a.script.replace("\\", "/").split("/")[0]
    results, dirs, norms = [], {}, {}
    runs = [(cos[0], "old"), (cos[0], "old-again"), (cos[1], "new")]
    for co, label in runs:
        d = keep / label / "check"
        d.mkdir(parents=True, exist_ok=True)
        print(f"  {a.script} at {label} ({co.sha}) ...", flush=True)
        p = subprocess.run([venv_python(tool), str(co.tools / a.script), "--keep", str(d)], cwd=co.tools / tool,
                           env=co.env(gear, site), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=a.timeout)
        if p.returncode != 0:
            results.append({"failed": [f"{a.script} at {label}: exit {p.returncode}: {p.stdout[-300:]}"]})
        n = norm_for(co, None, tmp, a.versions)
        n.roots.insert(0, (str(d), "<kept>"))
        dirs[label], norms[label] = d, n
    base = compare_trees(dirs["old"], dirs["old-again"], norms["old"], norms["old-again"])
    unstable = {d["file"] for d in base["differ"]} | set(base["only_old"]) | set(base["only_new"])
    r = compare_trees(dirs["old"], dirs["new"], norms["old"], norms["new"])
    r["differ"] = [d for d in r["differ"] if d["file"] not in unstable]
    r["only_old"] = [f for f in r["only_old"] if f not in unstable]
    r["only_new"] = [f for f in r["only_new"] if f not in unstable]
    r["unstable"] = sorted(unstable)
    results.append(r)
    return merge(results)


# ----------------------------------------------------------------------------------- commands
def _reexec_with_numpy() -> None:
    """The comparison needs numpy (and OpenCV or Pillow for pictures): use a tool's .venv if this Python lacks it."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        for tool in ("deepskyproc", "planetproc", "cometproc"):
            py = venv_python(tool)
            if py != sys.executable:
                os.execv(py, [py, str(Path(__file__).resolve()), *sys.argv[1:]])
        raise SystemExit("compare_runs needs numpy: run the one-click setup first, or install numpy and opencv") from None


def main(argv=None) -> int:
    if argv is None:
        _reexec_with_numpy()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, two=True):
        if two:
            p.add_argument("--a", required=True, help="the old version (branch, tag or commit)")
            p.add_argument("--b", default=".", help="the new version; '.' (default) is the working tree")
        p.add_argument("--keep", help="keep both versions' outputs in this folder (default: a temporary one, removed)")
        p.add_argument("--report", help="write the comparison as JSON to this file")
        p.add_argument("--versions", action="store_true",
                       help="also compare version numbers (normally taken out, so a version bump is not a difference)")
    p = sub.add_parser("samples", help="the sample library, tool by tool")
    common(p)
    p.add_argument("--only", default=",".join(SAMPLE_TOOLS))
    p.add_argument("--timeout", type=int, default=3600)
    p = sub.add_parser("run", help="one tool on any library (its _processed is set aside and put back)")
    common(p)
    p.add_argument("--tool", required=True, choices=ALL_TOOLS)
    p.add_argument("--library", required=True)
    p.add_argument("--gear", help="gear file for both runs (default: the sample gear file)")
    p.add_argument("--site", help="site file for both runs (default: the sample site file)")
    p.add_argument("--timeout", type=int, default=6 * 3600)
    p.add_argument("extra", nargs=argparse.REMAINDER, help="after --: more arguments for the tool's run command")
    p = sub.add_parser("check", help="a test script's kept outputs (it must take --keep DIR)")
    common(p)
    p.add_argument("script", help="relative to _tools, e.g. cometproc/tests/synthetic_check.py")
    p.add_argument("--timeout", type=int, default=3600)
    p = sub.add_parser("cli", help="--help, run --help and info of every tool")
    common(p)
    p = sub.add_parser("trees", help="two folders you made yourself")
    p.add_argument("old")
    p.add_argument("new")
    common(p, two=False)
    p.add_argument("--with-logs", action="store_true", help="compare log files too (normally skipped: timings)")
    a = ap.parse_args(argv)

    if a.cmd == "trees":
        old, new = Path(a.old).resolve(), Path(a.new).resolve()
        if not (old.is_dir() and new.is_dir()):
            print("both folders must exist")
            return 2
        r = compare_trees(old, new, Norm({str(old): "<root>"}, a.versions), Norm({str(new): "<root>"}, a.versions),
                          skip_logs=not a.with_logs)
        return report(merge([r]), a.report)

    tmp = Path(tempfile.mkdtemp(prefix="compare-"))
    keep = Path(a.keep).resolve() if a.keep else tmp / "outputs"
    sample = TOOLS_DIR / "sample_data"
    gear = Path(getattr(a, "gear", None) or sample / "sample_gear.json").resolve()
    site = Path(getattr(a, "site", None) or sample / "sample_site.json").resolve()
    GEAR_SITE.update({str(gear): "<gear file>", str(site): "<site file>"})
    cos = []
    try:
        cos = [Checkout(a.a, tmp, "old"), Checkout(a.b, tmp, "new")]
        print(f"old: {a.a} ({cos[0].sha})   new: {a.b} ({cos[1].sha})", flush=True)
        if a.cmd == "samples":
            results = []
            for tool in [t.strip() for t in a.only.split(",") if t.strip()]:
                if tool not in SAMPLE_TOOLS:
                    print(f"{tool} has no sample data (choose from {', '.join(SAMPLE_TOOLS)})")
                    return 2

                def lib_for(co, tool=tool):
                    # the old version's library, copied afresh to one path for each run: calibration masters
                    # and caches are named from the frames' paths, sizes and times, so both runs get the
                    # same ones (copytree keeps the times). Each run starts with no _processed.
                    src = cos[0].tools / "sample_data" / "library"
                    dst = tmp / f"library-{tool}"
                    if dst.exists():
                        shutil.rmtree(dst)
                    shutil.copytree(src, dst)
                    return dst
                results.append(run_tool_pair(cos, tool, lib_for, [], gear, site, a.timeout, keep, a.versions, tmp))
            results.append(cli_pair(cos, [t.strip() for t in a.only.split(",") if t.strip()], gear, site, a.versions, tmp))
            res = merge(results)
        elif a.cmd == "run":
            lib = Path(a.library).resolve()
            if not lib.is_dir():
                print(f"no library at {lib}")
                return 2
            extra = a.extra[1:] if a.extra[:1] == ["--"] else a.extra
            res = run_tool_pair(cos, a.tool, lambda co: lib, extra, gear, site, a.timeout, keep, a.versions, tmp)
        elif a.cmd == "check":
            res = run_check(a, cos, keep, gear, site, tmp)
        else:
            res = cli_pair(cos, ALL_TOOLS, gear, site, a.versions, tmp)
        return report(res, a.report)
    except subprocess.TimeoutExpired as e:
        print(f"timed out: {e.cmd}")
        return 2
    finally:
        for co in cos:
            co.close()
        if a.keep:
            print(f"outputs kept in {keep}")
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
