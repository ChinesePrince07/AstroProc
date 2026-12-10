# Installing AstroProc

There are two ways to get AstroProc:

- **The download**: a ready-made program for Windows, macOS (Apple silicon) or Linux. Most people want this.
- **The source**: the code from GitHub, set up by a one-click script. Use it on an Intel Mac, to follow
  the newest changes, or to change the code.

Both end with the same AstroProc folder, and both need an internet connection the first time. You
don't need Python: AstroProc downloads its own.

## Before you start

- **An internet connection** for the first start. Setup downloads [uv](https://docs.astral.sh/uv), a
  small program that installs Python, then Python 3.13 [1] and the libraries each tool needs.
- **A few minutes** for that first setup.
- **On Linux**, the system libraries AstroProc's window needs. On Debian and Ubuntu:

  ```
  sudo apt install libegl1 libxcb-cursor0 libxkbcommon-x11-0
  ```

  To build the program from the source, you also need `binutils` (`sudo apt install binutils`).
  The download needs glibc 2.35 or newer, the system library that every Linux program uses [2]. Ubuntu
  22.04, Debian 12, Fedora 36 and later have it [3]; `ldd --version` shows yours.
- **On macOS**, one step uses Terminal. You'll find it in **Applications → Utilities → Terminal**.

## The download

1. From the [latest release](https://github.com/mayersjd/AstroProc/releases/latest), download the file
   for your system:

   | System | File |
   |---|---|
   | Windows | `AstroProc-<version>-windows.zip` |
   | macOS (Apple silicon) | `AstroProc-<version>-macos.zip` |
   | Linux | `AstroProc-<version>-linux.tar.gz` |

2. Unpack it where you want your AstroProc folder.
3. Start it: double-click `AstroProc.exe` on Windows, or `AstroProc.app` on macOS (do the
   [macOS step](#macos) first). On Linux, run `./AstroProc` in the folder.
4. AstroProc offers **Set up all tools**. Say yes. It gives each tool its own Python environment: a
   private copy of Python and the libraries that tool needs, in a `.venv` folder inside the tool's
   folder. Its log shows the progress. It also makes a desktop shortcut on Windows, or an application menu
   entry on Linux.

**When it has worked**, the list on the left shows every tool without a warning icon, and the status
line under it says that all the tools are ready.

### Windows

The program isn't signed, so the first start shows "Windows protected your PC". Click **More info**,
then **Run anyway**.

### macOS

macOS marks a downloaded app, and refuses to open an unsigned one ("can't be opened"). It may also
run it from a hidden copy that can't find the tools beside it. Remove the mark once, before the first
start:

1. Open Terminal.
2. Type `xattr -dr com.apple.quarantine ` (with a space at the end), then drag the unpacked AstroProc
   folder into the Terminal window, so that its path is typed for you. The line then reads, for
   example, `xattr -dr com.apple.quarantine ~/Downloads/AstroProc-1.4.0-macos`.
3. Press Return, then double-click `AstroProc.app`.

The download is built for Apple silicon (M1 and later) [4]. On an Intel Mac, use [the source](#the-source).

### Updating the download

Download the new release and unpack it beside the old folder. Copy two files from the old
`_tools` folder to the new one: `astro_gear.json` (your gear) and `astro_site.json` (your sites).
Your photos, your results and AstroProc's own settings are kept elsewhere, so they stay as they are.

## The source

1. Get the code, in the folder where you want AstroProc:

   ```
   git clone https://github.com/mayersjd/AstroProc.git
   ```

   Without Git, use **Code → Download ZIP** on the GitHub page and unpack it.

2. Run the one-click setup in that folder:

   | System | What to do |
   |---|---|
   | Windows | Double-click `setup.bat` |
   | macOS | Double-click `setup.command`, or run `./setup.sh` in Terminal |
   | Linux | Run `./setup.sh` in a terminal |

   It installs uv if you don't have it, downloads Python 3.13, gives every tool its own Python
   environment (a `.venv` folder), builds the AstroProc program, and starts AstroProc. uv's installer comes from `astral.sh`;
   if you'd rather install uv yourself first, the setup uses the one you have.

**When it has worked**, the setup ends by starting AstroProc, and the top of the AstroProc folder has
the program: `AstroProc.exe` on Windows, `AstroProc.app` on macOS, or `AstroProc` on Linux. There is
also a shortcut: **AstroProc** on the Windows desktop, or an entry in the Linux application menu. Use
them to start AstroProc from then on.

The first build of the program takes a few minutes, and downloads [PyInstaller](https://pyinstaller.org).
Each system builds its own program, because PyInstaller can only build for the system it runs on [5]. If the build
can't be done (no internet, or `binutils` missing on Linux), setup says why and leaves a small
launcher script instead (`AstroProc.bat`, `AstroProc.command` or `AstroProc.sh`), so AstroProc still
starts [6].

### Updating the source

Get the new code, then run the setup again:

```
git pull
```

Then double-click `setup.bat` or `setup.command`, or run `./setup.sh`. Tools that are already set up
are skipped. The program is built again only if the AstroProc window itself changed [7]. Run the setup
again too if you move the AstroProc folder, so that the shortcut points to the new place.

### Setup options

The three setup scripts all run `_tools/setup_all.py`, and pass it these options [8]:

| Option | What it does |
|---|---|
| `--only cometproc,astrogui` | Sets up only these tools (folder names, separated by commas) |
| `--rebuild` | Deletes each chosen tool's `.venv` and makes it again |
| `--python 3.12` | Uses this Python version instead of 3.13 |
| `--no-launch` | Doesn't start AstroProc at the end |
| `--no-shortcut` | Doesn't make the desktop shortcut or menu entry |
| `--no-exe` | Doesn't build the program; leaves the launcher script instead |
| `--rebuild-exe` | Builds the program again, even if the window hasn't changed |
| `--keep-exe` | Keeps the program that is already there, such as a download's |
| `--no-tests` | Doesn't install pytest, which only the tests need |

For example, to move every tool to Python 3.12:

| System | Command |
|---|---|
| Windows | `setup.bat --rebuild --python 3.12` |
| macOS and Linux | `./setup.sh --rebuild --python 3.12` |

### Setting up one tool by hand

AstroProc can set up one tool: pick it on the left, then press **Set up environment…** on the **Run**
tab. To do it yourself, you need Python 3.10 or newer [9]. In the tool's folder (for example
`_tools/planetproc`):

| System | Commands |
|---|---|
| Windows | `py -3.13 -m venv .venv`, then `.venv\Scripts\python.exe -m pip install -r requirements.txt` |
| macOS and Linux | `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r requirements.txt` |

## What is in the AstroProc folder

```
AstroProc/                 the folder you unpacked or cloned (any name works)
  _tools/                  the tools, one folder each, and their guides
    astro_gear.json        your gear, saved from the Gear tab (made when you first save)
    astro_site.json        your sites, saved from the Site tab (made when you first save)
    doctor.bat, doctor.sh  the setup check (the same as Check setup in AstroProc)
  AstroProc.exe            the program (AstroProc.app on macOS, AstroProc on Linux)
  Results                  a link to your photo library's _processed folder
  setup.bat, setup.command, setup.sh   the one-click setup
```

Your photos don't go in this folder. You choose your photo library in AstroProc (**AstroProc
settings…**), and it can be on any drive. The results go into a `_processed` folder inside your photo
library. The `Results` link opens it from here: AstroProc makes the link after your first run, and
moves it when you choose another library. It never replaces a real folder that you named `Results` [10].

With the source, `git pull` changes only the code: your photos, results and the program are ignored
by Git.

## If something goes wrong

Press **Check setup** in AstroProc. Without the window, run `_tools\doctor.bat` on Windows or
`./_tools/doctor.sh` on macOS and Linux. It checks each tool's environment, ASTAP (the optional
plate solver), the free disk space, your gear and site files and the online services, and says how
to fix each problem it finds.

[Troubleshooting](TROUBLESHOOTING.md) explains the most common messages. The [user guide](USER-GUIDE.md)
shows a first run on the sample library and on your own photos.

## References

1. Setup's default Python: [`_tools/setup_all.py`, `--python`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/setup_all.py#L365).
2. The Linux download is built on Ubuntu 22.04: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/.github/workflows/release.yml#L42). Ubuntu 22.04's glibc is 2.35: Ubuntu, [libc6 in jammy (22.04)](https://packages.ubuntu.com/jammy/libc6).
3. Debian 12 has glibc 2.36 and Fedora 36 has 2.35: the GNU C Library, [*Release process*, distribution branch mapping](https://sourceware.org/glibc/wiki/Release).
4. The macOS download is built on GitHub's `macos-latest` runner: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/.github/workflows/release.yml#L38), which is arm64 (Apple M1): GitHub, [*Supported runners and hardware resources*](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
5. PyInstaller is not a cross-compiler: to make a Windows program it must run on Windows, and so on. PyInstaller, [project page](https://pypi.org/project/pyinstaller/).
6. The launcher script: code, [`_tools/setup_all.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/setup_all.py#L27); test, [`astrogui/tests/launcher_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/launcher_check.py#L2).
7. Ready tools are skipped: [`_tools/setup_all.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/setup_all.py#L30). The program is rebuilt when the window's source hash changes: code, [`astrogui/build_exe.py`, `source_hash`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/build_exe.py#L101); test, [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/exe_check.py#L83).
8. [`_tools/setup_all.py`, the options](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/setup_all.py#L351-L365).
9. [`astrogui/pyproject.toml`, `requires-python`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/pyproject.toml#L12); each tool's `pyproject.toml` says the same.
10. Code, [`astrogui/core/resultslink.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/resultslink.py#L8); test, [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/results_check.py#L105-L106).
