"""Take personal details out of text and JSON before it is shared (the bug-report bundle). Qt-free.

Removed:
  * the folders AstroProc knows (the library, the tools, its data folder, temporary files, the home
    folder), replaced by a name such as <library>; any other absolute path keeps its last part only;
  * the user's and the computer's names;
  * the observing site: saved site names, coordinates, time zones, and the values worked out from the
    site (the Sun's altitude and azimuth, eclipse contact times and the like).

It errs towards removing too much. It can't know that a folder or file name inside the library is
private, so those stay, and the person is told to look before sharing.
"""
from __future__ import annotations

import json
import re

REMOVED = "<removed>"

# a JSON or settings key is split into words (at "_", "." and "-"); any of these words marks it
LOCATION_WORDS = {"lat", "lon", "lng", "latitude", "longitude", "sitelat", "sitelong", "siteelev", "gps", "site",
                  "observer", "location", "timezone", "tz", "elevation", "alt", "az", "altitude", "azimuth",
                  "airmass", "parallactic", "contacts"}
# whole keys that give the site away without one of those words
LOCATION_KEYS = {"local_time", "greatest_eclipse", "track_deg", "site_h", "site_height_m"}
# the Moon's libration and the Sun's sub-point are "latitudes" too, but not ours; site_from_gps is a mode
NOT_LOCATION_WORDS = {"libration", "subsolar", "sub", "heliographic", "colongitude"}
NOT_LOCATION_KEYS = {"site_from_gps"}

_COORD_WORDS = {"lat", "lon", "lng", "latitude", "longitude", "sitelat", "sitelong"}
_NAME_KEYS = {"site_name"}

_SEP = r"(?:\\\\|\\|/)"
_NUMBER = r"[-+]?\d+(?:\.\d+)?"
_DECIMAL = re.compile(r"(?<![\w.])[-+]?\d{1,3}\.\d{2,}(?![\d])")
_PAIR = re.compile(r"(?<![\w.])([-+]?\d{1,3}\.\d{3,})(\s*(?:,|%2C)\s*)([-+]?\d{1,3}\.\d{3,})(?!\d)", re.I)
_HEMI = re.compile(r"\d{1,3}(?:\.\d+)?\s*°?\s*[NS]\b[\s,;/]+\d{1,3}(?:\.\d+)?\s*°?\s*[EW]\b")
_ASSIGN = re.compile(r"(?i)(?<![A-Za-z])((?:site_?)?(?:lat|lon|lng|latitude|longitude|elevation_m|height_m|site_h)"
                     r"(?:_deg)?[\"']?\s*[=:]\s*[\"']?)" + _NUMBER)
_SITE_FLAG = re.compile(r"(--site(?:[ =]+))(\"[^\"]*\"|'[^']*'|[-+\d.,]+)")
_SITE_NAME_FLAG = re.compile(r"(--site-name(?:[ =]+))(\"[^\"]*\"|'[^']*'|\S+)")
_ZONE = re.compile(r"\b(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)"
                   r"/[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+)?")

# any other absolute path: Windows drive, UNC share, or a POSIX path under a usual top folder
_PART = r"(?:[^\\/:*?\"<>|\r\n]*(?=[\\/])|[^\s\\/:*?\"'<>|,;()\[\]]+)"
_WIN_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(?:" + _SEP + _PART + r")+")
_UNC_PATH = re.compile(r"(?<![\\\w:])\\\\{1,3}[\w.$-]+(?:" + _SEP + _PART + r")+")
_POSIX_PATH = re.compile(r"(?<![\w<>.\-/])/(?:home|Users|root|mnt|media|Volumes|var|tmp|private|opt|srv|data|run|usr)"
                         r"(?:/" + _PART + r")+")
_GENERIC_NAMES = {"user", "users", "root", "admin", "home", "public", "default", "owner", "localhost", "astro"}


def key_words(key: str) -> set[str]:
    return {w for w in re.split(r"[_.\-\s]+", key.lower()) if w}


def is_location_key(key) -> bool:
    k = str(key).lower()
    last = k.rsplit(".", 1)[-1]
    if last in NOT_LOCATION_KEYS:
        return False
    if last in LOCATION_KEYS:
        return True
    words = key_words(k)
    return bool(words & LOCATION_WORDS) and not words & NOT_LOCATION_WORDS


class Scrubber:
    """Learn what is private (`add_path`, `add_person`, `learn`), then `text` and `data` remove it.
    Learn everything first: a value learned from one file must also go from the files before it."""

    def __init__(self):
        self._paths: dict[str, str] = {}          # path -> placeholder
        self._people: dict[str, str] = {}         # user or computer name -> placeholder
        self.site_names: set[str] = set()
        self.coordinates: set[float] = set()
        self._compiled = None

    # ---------------------------------------------------------------- learning
    def add_path(self, path, placeholder: str) -> None:
        p = str(path or "").strip().rstrip("\\/")
        if len(p) < 4 or re.fullmatch(r"[A-Za-z]:", p):     # "/", "C:\" and the like say nothing
            return
        self._paths.setdefault(p, placeholder)
        self._compiled = None

    def add_person(self, name: str, placeholder: str) -> None:
        n = str(name or "").strip()
        if len(n) >= 3 and n.lower() not in _GENERIC_NAMES:
            self._people.setdefault(n, placeholder)

    def add_site_name(self, name) -> None:
        n = str(name or "").strip()
        if len(n) >= 3 and n.lower() not in ("auto", "local", "none", REMOVED):
            self.site_names.add(n)

    def add_coordinate(self, value) -> None:
        if isinstance(value, bool):
            return
        try:
            x = float(value)
        except (TypeError, ValueError):
            return
        if 1.0 <= abs(x) <= 180.0:
            self.coordinates.add(abs(x))

    def learn(self, obj, inside_site: bool = False) -> None:
        """Collect site names and coordinates from parsed JSON (a site file, settings, a report)."""
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = str(k).lower()
                last = key.rsplit(".", 1)[-1]
                words = key_words(key)
                if words & _COORD_WORDS and not words & NOT_LOCATION_WORDS:
                    self.add_coordinate(v)
                if isinstance(v, str) and (last in _NAME_KEYS or (inside_site and last == "name")
                                           or (last == "locked" and "sites" in obj)):
                    self.add_site_name(v)
                self.learn(v, inside_site or key in ("site", "sites"))
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                self.learn(v, inside_site)

    def learn_text(self, text: str) -> None:
        """Collect site names and coordinates from a command line or a log."""
        for m in _SITE_NAME_FLAG.finditer(text):
            self.add_site_name(m[2].strip("\"'"))
        for m in _SITE_FLAG.finditer(text):
            for part in m[2].strip("\"'").split(",")[:2]:
                self.add_coordinate(part)
        for m in _PAIR.finditer(text):
            if _is_place(m[1], m[3]):
                self.add_coordinate(m[1])
                self.add_coordinate(m[3])

    # ---------------------------------------------------------------- removing
    def _patterns(self):
        if self._compiled is None:
            out = []
            for path, name in sorted(self._paths.items(), key=lambda kv: -len(kv[0])):
                parts = [re.escape(x) for x in re.split(r"[\\/]+", path)]
                windows = bool(re.match(r"[A-Za-z]:|\\\\", path))
                rx = _SEP.join(parts)
                if path.startswith("\\\\"):
                    rx = r"\\{2,4}" + _SEP.join(parts[1:])
                # not the start of a longer name ("Photos" in "Photos2" or "Photos Old\x"): that is
                # another folder, left for the any-other-path rule to remove whole
                rx += r"(?![\w\-])(?!(?: [\w.()\[\]]+)+[\\/])"
                out.append((re.compile(rx, re.I if windows else 0), name))
            self._compiled = out
        return self._compiled

    def _coordinate(self, text: str) -> bool:
        """Is this decimal number one of the known coordinates, at the precision it is written with?"""
        x = abs(float(text))
        tol = 0.5 * 10 ** -min(len(text.split(".")[1]), 6) + 1e-9
        return any(abs(x - c) <= tol for c in self.coordinates)

    def text(self, s: str) -> str:
        for rx, name in self._patterns():
            s = rx.sub(lambda _m, n=name: n, s)
        s = _WIN_PATH.sub(_last_part, s)
        s = _UNC_PATH.sub(_last_part, s)
        s = _POSIX_PATH.sub(_last_part, s)
        s = _SITE_NAME_FLAG.sub(lambda m: m[1] + REMOVED, s)
        s = _SITE_FLAG.sub(lambda m: m[1] + REMOVED, s)
        s = _ASSIGN.sub(lambda m: m[1] + REMOVED, s)
        s = _HEMI.sub("<coordinates>", s)
        s = _PAIR.sub(lambda m: "<coordinates>" if _is_place(m[1], m[3]) else m[0], s)
        if self.coordinates:
            s = _DECIMAL.sub(lambda m: REMOVED if self._coordinate(m[0]) else m[0], s)
        s = _ZONE.sub("<timezone>", s)
        for name in sorted(self.site_names, key=len, reverse=True):
            s = _word(name).sub("<site>", s)
        for name, placeholder in sorted(self._people.items(), key=lambda kv: -len(kv[0])):
            s = _word(name).sub(lambda _m, p=placeholder: p, s)
        return s

    def data(self, obj):
        """A copy of parsed JSON with location entries removed and every string scrubbed. An empty,
        true or false value stays, so it still shows whether something was set."""
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if is_location_key(k) and not (v is None or isinstance(v, bool) or v in ("", "auto", "local")
                                               or v == {} or v == []):
                    out[self.text(str(k))] = REMOVED
                else:
                    out[self.text(str(k))] = self.data(v)
            return out
        if isinstance(obj, (list, tuple)):
            return [self.data(v) for v in obj]
        if isinstance(obj, str):
            return self.text(obj)
        if isinstance(obj, float) and self.coordinates:
            m = _DECIMAL.fullmatch(repr(obj))           # a coordinate under a key that doesn't say so
            if m and len(m[0].split(".")[1]) >= 3 and self._coordinate(m[0]):
                return REMOVED
        return obj

    def json_text(self, raw: str) -> str:
        """Scrubbed JSON from the text of a JSON file; a file that doesn't parse is scrubbed as text."""
        try:
            obj = json.loads(raw)
        except ValueError:
            return self.text(raw)
        return json.dumps(self.data(obj), indent=2) + "\n"

    def log(self, raw: str) -> str:
        """A run's log, line by line. The tools' events ("@ {json}") are scrubbed as JSON."""
        out = []
        for line in raw.splitlines():
            if line.startswith("@ "):
                try:
                    out.append("@ " + json.dumps(self.data(json.loads(line[2:]))))
                    continue
                except ValueError:
                    pass
            out.append(self.text(line))
        return "\n".join(out) + "\n"


def _is_place(a: str, b: str) -> bool:
    """Two decimals that could be a latitude and longitude (not two small measurements)."""
    x, y = abs(float(a)), abs(float(b))
    return max(x, y) >= 1.0 and min(x, y) <= 90.0 and max(x, y) <= 180.0


def _word(name: str) -> re.Pattern:
    """`name` as a whole word, not inside a placeholder such as <home>."""
    return re.compile(r"(?<![A-Za-z0-9<])" + re.escape(name) + r"(?![A-Za-z0-9>])", re.I)


def _last_part(m: re.Match) -> str:
    parts = [p for p in re.split(r"[\\/]+", m[0]) if p]
    return "<path>/" + parts[-1] if len(parts) > 1 else "<path>"
