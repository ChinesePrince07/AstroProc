"""Read a tool's command-line options from its argparse `--help` text.

This is how the GUI learns tool-specific options (--target, --night, --site,
--planet ...) without knowing the tools: a new option added to a tool shows up
in the GUI the next time it starts.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

# Options the GUI sets itself (they get their own controls); never shown as tool options.
MANAGED = {"-h", "--help", "--version", "--root", "--config", "--json", "--review", "--from",
           "--overwrite", "--workers", "--set", "--gear-setup", "--gear-confirmed", "--site-name"}
DIR_METAVARS = {"ROOT", "DIR", "TARGET", "SESSION", "OUT", "OUTPUT_DIR", "FOLDER"}
FILE_METAVARS = {"FILE", "CONFIG", "IMAGE", "PATH"}
TEXT_METAVARS = {"NAME"}          # e.g. astroplan's --target NAME: a target's name, not a folder


# command-line shorthand in a flag, spelt out in its label
LABEL_WORDS = {"dir": "folder", "out": "output", "id": "ID", "utc": "UTC", "jpl": "JPL", "fwhm": "FWHM",
               "csv": "CSV", "json": "JSON", "tz": "time zone", "lat": "latitude", "lon": "longitude",
               "alt": "altitude", "min": "minimum", "max": "maximum", "num": "number", "iso": "ISO", "nd": "ND",
               "snr": "SNR", "hdr": "HDR", "ra": "RA", "dec": "Dec", "fits": "FITS", "exif": "EXIF"}
# metavars that only name a type: the placeholder says what the option is for instead
GENERIC_METAVARS = DIR_METAVARS | FILE_METAVARS | TEXT_METAVARS | {"N", "NUM", "DAYS", "HOURS", "DEG", "X", "VALUE",
                                                                  "TEXT", "STR", "INT", "FLOAT", "LIST"}


@dataclass
class OptionSpec:
    flag: str                         # the long flag, e.g. "--target"
    flags: list[str] = field(default_factory=list)
    metavar: str | None = None        # None: a switch (store_true)
    choices: list[str] | None = None
    help: str = ""
    required: bool = False
    repeatable: bool = False
    kind: str = "text"                # switch | choice | dir | file | text

    @property
    def label(self) -> str:
        """The field's label in the window: the flag's words in sentence case, with the command line's
        shorthand spelt out ("--output-dir" -> "Output folder", "--skip-done" -> "Skip done")."""
        if self.flag == "--out":           # its own folder (or file) for the result: "Output" sat beside "Output folder"
            return "Result file" if self.kind == "file" else "Results folder"
        words = [LABEL_WORDS.get(w, w) for w in self.flag.lstrip("-").split("-") if w]
        text = " ".join(words).replace("f ratio", "f-ratio").replace("f number", "f-number") or self.flag
        return text[:1].upper() + text[1:]

    @property
    def hint(self) -> str:
        """The field's placeholder: a format the value must follow (YYYY-MM-DD, SECTION.KEY=VALUE) as it is,
        else what the option is for, from its help (a bare DIR, NAME or N says nothing)."""
        mv = self.metavar or ""
        # a format (YYYY-MM-DD, SECTION.KEY=VALUE, HH:MM) is shown as it is; a bare name in capitals (ID, LIMIT,
        # MIN_ALT) says nothing, so the help is used instead
        if mv and not mv.replace("_", "").isalpha():
            return mv
        # its first clause: up to "; ", " (" or the end of a sentence (not the full stop of "e.g." or "i.e.")
        first = re.split(r";|\s\(|(?<!e\.g)(?<!i\.e)\.\s", self.help or "", maxsplit=1)[0].strip().rstrip(".:,")
        if len(first) > 70:
            first = first[:68].rsplit(" ", 1)[0] + "…"
        return (first[:1].upper() + first[1:]) if first else ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "OptionSpec":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


_HEADER = re.compile(r"^\S.*:\s*$")
_OPT_LINE = re.compile(r"^ {1,4}(-\S.*)$")


def _usage_block(text: str) -> str:
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.lower().startswith("usage:"):
            out.append(ln[6:])
            for nxt in lines[i + 1:]:
                if not nxt.strip():
                    break
                out.append(nxt)
            break
    return " ".join(out)


def _required_flags(usage: str) -> set[str]:
    prev = None
    s = usage
    while prev != s:
        prev = s
        s = re.sub(r"\[[^\[\]]*\]", " ", s)
    return set(re.findall(r"(?<!\S)(--?[A-Za-z][\w-]*)", s))


def _parse_invocation(inv: str):
    flags, metavar, choices = [], None, None
    for variant in inv.split(", "):
        parts = variant.strip().split(" ", 1)
        if not parts or not parts[0].startswith("-"):
            continue
        flags.append(parts[0])
        if len(parts) > 1:
            mv = parts[1].strip()
            m = re.fullmatch(r"\{([^{}]*)\}", mv)
            if m:
                choices = [c for c in m.group(1).split(",") if c]
            metavar = mv
    return flags, metavar, choices


def parse_help(text: str) -> list[OptionSpec]:
    """All optional arguments in an argparse help text, in order."""
    required = _required_flags(_usage_block(text))
    specs: list[OptionSpec] = []
    section = ""
    cur: dict | None = None

    def flush():
        nonlocal cur
        if cur is None:
            return
        flags, metavar, choices = _parse_invocation(cur["inv"])
        if flags:
            long = next((f for f in flags if f.startswith("--")), flags[0])
            help_text = " ".join(cur["help"]).strip()
            mv = (metavar or "").upper()
            if choices:
                kind = "choice"
            elif metavar is None:
                kind = "switch"
            elif mv in DIR_METAVARS or (long in ("--target", "--session", "--root", "--out") and mv not in TEXT_METAVARS):
                kind = "dir"
            elif mv in FILE_METAVARS:
                kind = "file"
            else:
                kind = "text"
            specs.append(OptionSpec(
                flag=long, flags=flags, metavar=metavar, choices=choices, help=help_text,
                required=any(f in required for f in flags),
                repeatable="repeatable" in help_text.lower(), kind=kind))
        cur = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if _HEADER.match(line) and not line.lower().startswith("usage:"):
            flush()
            section = line.lower()
            continue
        if section == "" or "positional" in section:
            continue
        m = _OPT_LINE.match(line)
        if m:
            flush()
            body = m.group(1)
            bits = re.split(r"\s{2,}", body, maxsplit=1)
            cur = {"inv": bits[0], "help": [bits[1]] if len(bits) > 1 else []}
        elif cur is not None:
            cur["help"].append(line.strip())
    flush()
    return specs


def subcommands(text: str) -> list[str]:
    """Subcommands listed in a top-level help text: '{scan,process,run}' in the usage."""
    m = re.search(r"\{([\w,-]+)\}", _usage_block(text))
    return m.group(1).split(",") if m else []
