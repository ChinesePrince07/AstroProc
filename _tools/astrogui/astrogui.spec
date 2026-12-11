# PyInstaller spec for AstroProc: AstroProc.exe on Windows and AstroProc on Linux (one file each, no
# console window), AstroProc.app on macOS (an application bundle; PyInstaller can only build for the
# system it runs on). Setup builds it (build_exe.py, started by setup_all.py). Only AstroProc itself (and the suite's guides, for the Help tab) is inside the
# exe: the processing tools are run from their own folders, so changes to them never need a rebuild.
# -*- mode: python ; coding: utf-8 -*-

# The suite's guides travel inside the exe (the Help tab reads the copy in the tools folder when there
# is one, else this one). They keep the folder's layout: what is in _tools (one folder up from this file)
# goes in help/_tools, the documents at the top of the AstroProc folder (two up) in help/.
import os
import re
import sys
_TOOLS = os.path.abspath(os.path.join(SPECPATH, ".."))
_ROOT = os.path.dirname(_TOOLS)
_HELP = [(os.path.join(_TOOLS, f), d) for f, d in [
    ("docs", "help/_tools/docs"), ("astro-pipeline-interface.md", "help/_tools"),
    ("ROADMAP.md", "help/_tools"), (os.path.join("astrogui", "README.md"), "help/_tools/astrogui"),
    (os.path.join("astrogui", "DEVELOPING.md"), "help/_tools/astrogui")]]
_HELP += [(os.path.join(_ROOT, f), "help") for f in ("README.md", "CONTRIBUTING.md", "DATA-CREDITS.md")]
# the window's pictures: the app icon (every window's) and the tool, button and status icons (ui/look.py)
_ART = [(os.path.join(SPECPATH, "icons", "AstroProc.ico"), "icons"),
        (os.path.join(SPECPATH, "astrogui", "ui", "art"), os.path.join("astrogui", "ui", "art"))]

a = Analysis(
    ["astrogui_main.py"],
    pathex=["."],
    binaries=[],
    datas=_HELP + _ART,
    hiddenimports=[],
    excludes=["tkinter", "numpy", "scipy", "PIL", "cv2", "rawpy",
              "deepskyproc", "eclipseproc", "cometproc", "planetproc"],
    noarchive=False,
)
pyz = PYZ(a.pure)
_COMMON = dict(name="AstroProc", console=False, upx=False, debug=False, strip=False)
# the program's icon (icons/README.md): .ico in the Windows exe, .icns in the macOS bundle. A Linux
# binary carries none; setup installs the icon for the application menu instead.
_ICONS = os.path.join(SPECPATH, "icons")

if sys.platform == "darwin":
    # macOS: a one-folder program wrapped in AstroProc.app (a one-file program inside an .app starts slowly
    # and PyInstaller advises against it)
    _version = re.search(r'__version__\s*=\s*"([^"]+)"',
                         open(os.path.join(SPECPATH, "astrogui", "__init__.py"), encoding="utf-8").read()).group(1)
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **_COMMON)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="AstroProc")
    app = BUNDLE(coll, name="AstroProc.app", icon=os.path.join(_ICONS, "AstroProc.icns"),
                 info_plist={"CFBundleDisplayName": "AstroProc", "CFBundleShortVersionString": _version,
                             "NSHighResolutionCapable": True})
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], runtime_tmpdir=None,
              icon=os.path.join(_ICONS, "AstroProc.ico") if sys.platform == "win32" else None, **_COMMON)
