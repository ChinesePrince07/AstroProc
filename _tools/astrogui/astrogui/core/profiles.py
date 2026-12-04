"""Settings profiles: JSON config files in the tools' own format ({"section": {"key": value}}).

A profile holds only the settings that differ from the tool's defaults (as
reported by `info`), plus any "_comment" keys, which tools ignore. Profiles live
in %APPDATA%\\AstroProc\\profiles\\<tool>\\; a tool's own settings file in its folder
(cometproc_settings.json) is offered as a profile too.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .paths import sub_dir

DEFAULTS_NAME = "Defaults"


def split_key(key: str) -> tuple[str, str]:
    section, _, name = key.partition(".")
    return section, name


def nest(flat: dict) -> dict:
    out: dict = {}
    for key, val in flat.items():
        sec, name = split_key(key)
        if not name:
            out[sec] = val
        else:
            out.setdefault(sec, {})[name] = val
    return out


def flatten(cfg: dict) -> tuple[dict, dict]:
    """(settings as {"section.key": value}, comments as {"section" or "": {"_comment": ...}})."""
    flat, comments = {}, {}
    for sec, items in (cfg or {}).items():
        if sec.startswith("_"):
            comments.setdefault("", {})[sec] = items
            continue
        if isinstance(items, dict):
            for k, v in items.items():
                if k.startswith("_"):
                    comments.setdefault(sec, {})[k] = v
                else:
                    flat[f"{sec}.{k}"] = v
        else:
            flat[sec] = items
    return flat, comments


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or (type(a) is type(b) and a == b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    return a == b


# --------------------------------------------------------------------------- values <-> text
def format_value(value, typ: str = "") -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list) and all(_plain(v) for v in value):
        return ", ".join(str(v) for v in value)            # natural, eye: not ["natural", "eye"]
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


def _plain(v) -> bool:
    """A list item the Settings tab can show bare: a number, or text with no comma or bracket in it."""
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float)):
        return True
    return isinstance(v, str) and bool(v.strip()) and not any(c in v for c in ',[]{}"') and v == v.strip()


def parse_value(text: str, typ: str, default=None):
    """The value typed into the form, as the setting's type. Raises ValueError with a readable message."""
    t = (typ or "").lower()
    s = text.strip()
    nullable = "null" in t or default is None
    if s == "" and nullable:
        return None
    if t == "bool":
        if s.lower() in ("true", "1", "yes", "on"):
            return True
        if s.lower() in ("false", "0", "no", "off"):
            return False
        raise ValueError("expected true or false")
    if t == "int":
        try:
            return int(s)
        except ValueError:
            f = float(s)
            if f.is_integer():
                return int(f)
            raise ValueError("expected a whole number") from None
    if t == "float":
        try:
            return float(s)
        except ValueError:
            raise ValueError("expected a number") from None
    if t == "list" and not s.startswith("["):              # natural, eye (as the tab shows a list)
        out = []
        for part in (x.strip() for x in s.split(",")):
            if not part:
                continue
            try:
                v = json.loads(part)
                out.append(v if isinstance(v, (int, float)) and not isinstance(v, bool) else part)
            except ValueError:
                out.append(part)
        return out
    if t in ("list", "dict"):
        try:
            v = json.loads(s)
        except ValueError as e:
            raise ValueError(f"expected JSON ({'[...]' if t == 'list' else '{...}'}): {e}") from None
        if t == "list" and not isinstance(v, list):
            raise ValueError("expected a list in [ ]")
        if t == "dict" and not isinstance(v, dict):
            raise ValueError("expected an object in { }")
        return v
    if t == "str":
        return text
    # number|null, NoneType or unknown: JSON if it parses, else text
    try:
        return json.loads(s)
    except ValueError:
        return text


# --------------------------------------------------------------------------- profiles
TOOL_FOLDER_NAME = "Tool folder settings"


@dataclass
class Profile:
    name: str
    path: Path | None          # None for the built-in defaults
    kind: str                  # defaults | tool | user

    @property
    def display(self) -> str:
        """The profile's name in the window, and in the Queue's Settings column: a settings file in the tool's
        folder is "Tool folder settings", not its file name ("lunarproc_settings")."""
        return TOOL_FOLDER_NAME if self.kind == "tool" else self.name

    @property
    def label(self) -> str:
        """Its entry in the Profile list (the file's name too, for a settings file in the tool's folder)."""
        if self.kind == "tool":
            return f"{TOOL_FOLDER_NAME} ({self.path.name if self.path else self.name + '.json'})"
        return self.name


def user_profile_dir(tool_name: str) -> Path:
    return sub_dir("profiles") / tool_name


def safe_name(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return s or "profile"


def list_profiles(tool_name: str, tool_settings_files: list[Path]) -> list[Profile]:
    out = [Profile(DEFAULTS_NAME, None, "defaults")]
    for p in tool_settings_files:
        out.append(Profile(p.stem, p, "tool"))
    d = user_profile_dir(tool_name)
    if d.is_dir():
        for p in sorted(d.glob("*.json"), key=lambda q: q.stem.lower()):
            out.append(Profile(p.stem, p, "user"))
    return out


@dataclass
class LoadedProfile:
    values: dict              # {"section.key": value}, as stored (may include unknown keys)
    comments: dict
    unknown: list[str]        # keys the tool doesn't have (any more)


def load_profile(path: Path | None, settings: list[dict]) -> LoadedProfile:
    if path is None:
        return LoadedProfile({}, {}, [])
    cfg = json.loads(path.read_text(encoding="utf-8"))
    flat, comments = flatten(cfg)
    known = {s["key"] for s in settings}
    return LoadedProfile(flat, comments, [k for k in flat if k not in known])


def overrides_only(values: dict, settings: list[dict]) -> dict:
    """Keep the known settings that differ from the tool's defaults."""
    defaults = {s["key"]: s.get("default") for s in settings}
    return {k: v for k, v in values.items() if k in defaults and not _same(v, defaults[k])}


def build_config(values: dict, settings: list[dict], comments: dict | None = None) -> dict:
    cfg = nest(overrides_only(values, settings))
    for sec, items in (comments or {}).items():
        if sec == "":
            cfg = {**items, **cfg}
        elif sec in cfg and isinstance(cfg[sec], dict):
            cfg[sec] = {**items, **cfg[sec]}
    return cfg


def save_profile(path: Path, values: dict, settings: list[dict], comments: dict | None = None) -> None:
    cfg = build_config(values, settings, comments)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
