"""Settings helpers shared by the tools: merging JSON config files into defaults, writing
them out, and describing them for a GUI (type, default, a help line from the comment after
each setting in the defaults' source, and the allowed values where they are fixed)."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path


def merge(base: dict, extra: dict, path: str = "") -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if k.startswith("_"):
            continue                  # allow "_comment" keys in config files
        if k not in out:
            raise ValueError(f"Unknown setting '{path}{k}' in config")
        if isinstance(out[k], dict):
            if not isinstance(v, dict):
                raise ValueError(f"Setting '{path}{k}' must be a section")
            out[k] = merge(out[k], v, f"{path}{k}.")
        else:
            out[k] = v
    return out


def load_config(defaults: dict, path: str | Path | None = None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(defaults)
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = merge(cfg, json.load(fh))
    if overrides:
        cfg = merge(cfg, overrides)
    return cfg


def apply_sets(over: dict, items) -> dict:
    """The tools' `--set SECTION.KEY=VALUE` options (repeatable; the value is JSON, else text) added
    to the override dict `over`, which is returned. ValueError for an item without SECTION.KEY=."""
    for item in items or []:
        key, sep, val = item.partition("=")
        section, dot, name = key.strip().partition(".")
        if not sep or not dot or not name:
            raise ValueError(f"--set needs SECTION.KEY=VALUE, got '{item}'")
        try:
            value = json.loads(val)
        except ValueError:
            value = val
        over.setdefault(section, {})[name] = value
    return over


def write_default_config(defaults: dict, path: str | Path) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(defaults, fh, indent=2)
        fh.write("\n")


def comments(path: Path) -> dict[tuple[str, str], str]:
    """The comment after each setting in a DEFAULTS source file (and its continuation lines):
    {(section, key): text}. Sections are `    "name": {` lines (or `_INV.update({` for
    cometproc's inventory additions); settings are `"key": value,  # comment` lines."""
    out: dict[tuple[str, str], str] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    section, last = None, None
    for ln in lines:
        m = re.match(r'^    "(\w+)": (?:\{|copy\.deepcopy)', ln)
        if m:
            section, last = m.group(1), None
            continue
        if re.match(r'^_INV\.update\(\{', ln):
            section, last = "inventory", None
            continue
        m = re.match(r'^ {4,8}"(\w+)":\s*(.*?)(?:#\s*(.*))?$', ln)
        if m and section:
            last = (section, m.group(1))
            if m.group(3):
                out[last] = m.group(3).strip()
            continue
        m = re.match(r'^\s{20,}#\s*(.*)$', ln)
        if m and last and last in out:
            out[last] += " " + m.group(1).strip()
            continue
        if not ln.strip().startswith("#"):
            last = None
    return out


def describe_settings(defaults: dict, sources: list[Path] | None = None, choices: dict | None = None,
                      extra_help: dict | None = None) -> list[dict]:
    """Flat list of settings with type, default and, where known, help and choices, for a GUI.
    sources: DEFAULTS source files to take the help from (later ones win)."""
    helps: dict = {}
    for src in sources or []:
        helps.update(comments(Path(src)))
    for k, v in (extra_help or {}).items():
        helps.setdefault(tuple(k.split(".", 1)), v)
    out = []
    for section, items in defaults.items():
        for key, val in items.items():
            typ = "number|null" if val is None else type(val).__name__
            d = {"key": f"{section}.{key}", "default": val, "type": typ}
            h = helps.get((section, key))
            if h:
                d["help"] = h
            if choices and d["key"] in choices:
                d["choices"] = choices[d["key"]]
            out.append(d)
    return out
