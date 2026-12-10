"""AstroProc: one window for every astrophotography processing tool in _tools.

The GUI never bundles the tools. It finds them next to itself, runs each from its
own folder (its .venv Python, else the py launcher) and asks the tool itself what
it can do (`info`, `--help`) every time, so updated tools are picked up without
rebuilding the AstroProc program.
"""
__version__ = "1.4.5"
