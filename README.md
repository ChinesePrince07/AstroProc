# AstroProc

[![Tests](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml/badge.svg)](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml)
[![Docs](https://github.com/mayersjd/AstroProc/actions/workflows/docs.yml/badge.svg)](https://mayersjd.github.io/AstroProc/)

AstroProc processes astrophotography for you. You point it at the folder that holds your astro photos
and videos. It finds them, keeps the sharpest frames, corrects for your camera and optics, adds the
frames together into one cleaner picture, and finishes it. The results go into a `_processed` folder
beside your photos. It never changes your original files, and
it never overwrites an earlier result [1].

It is for anyone who takes pictures of the night sky with a camera or a telescope and would rather
not process every night by hand. You don't need to know Python or use a terminal: AstroProc is one
window, and it sets up everything it needs on its first start.

![Results from AstroProc's sample library: a star field with a nebula, Jupiter, the Moon and the Sun](_tools/docs/images/sample-results.jpg)

*What AstroProc makes from its own small sample library [2], which you can try yourself.*

The docs are also a website, with search: [mayersjd.github.io/AstroProc](https://mayersjd.github.io/AstroProc/).

## What it processes

| Your photos | The tool that does it |
|---|---|
| Nebulae, galaxies and star clusters: many long exposures of one object | [Deep-sky processing](_tools/deepskyproc/README.md) |
| Planets: videos, or bursts of short photos | [Planetary processing](_tools/planetproc/README.md) |
| The Moon: videos or photos, at any phase | [Lunar processing](_tools/lunarproc/README.md) |
| The Sun in white light, through a safe solar filter | [Solar processing](_tools/solarproc/README.md) |
| Solar and lunar eclipses | [Eclipse processing](_tools/eclipseproc/README.md) |
| Comets | [Comet processing](_tools/cometproc/README.md) |
| Planning a night: what is up, when, and how it fits your gear | [Target planning](_tools/astroplan/README.md) |

Each tool finds its own photos by the names of the folders they are in, such as `Jupiter`,
`M42 - Orion Nebula` or `Moon`. Each tool's guide lists the names it looks for.

## Get AstroProc

Download the file for your system from the
[latest release](https://github.com/mayersjd/AstroProc/releases/latest) and unpack it where you want
your AstroProc folder:

| System | File | Start it with |
|---|---|---|
| Windows | `AstroProc-<version>-windows.zip` | `AstroProc.exe` |
| macOS (Apple silicon) [3] | `AstroProc-<version>-macos.zip` | `AstroProc.app`, after one step: see [Install](_tools/docs/INSTALL.md#macos) |
| Linux (Ubuntu 22.04, Debian 12, Fedora 36 or later) [4] | `AstroProc-<version>-linux.tar.gz` | `./AstroProc` |

The programs are not signed, so Windows and macOS warn you the first time.
[Install](_tools/docs/INSTALL.md) says what to click, what Linux needs first, and how to set up
from the source code instead.

## Your first run

1. **Start AstroProc.** It offers **Set up all tools**. Say yes: it downloads what the tools need,
   including their own copy of Python. This takes several minutes and needs an internet connection.
2. **Take the tour.** A short tour shows you around the window. Once the tools are set up, open the
   **Help** tab and press **Take the tour** again. Its last step runs a tool on the sample library, so
   you can see a whole run and its results without your own photos.
3. **Choose your photo library** in **AstroProc settings…**: the folder that holds your astro photos,
   on any drive. Your photos stay where they are; nothing is copied or moved.
4. **Describe your gear** (your cameras, and your telescopes or lenses) in the **Gear** tab, and where
   you observe from in the **Site** tab. The tools use them to measure and check your pictures.
5. **Run a tool** from the **Run** tab. When it finishes, the **Results** tab shows what it made.

If something doesn't work, press **Check setup** at the top of the window. It checks each tool's
set-up, your gear and site, the free disk space and the online services, and says how to fix each
problem it finds.

## Where to go next

- The [user guide](_tools/docs/USER-GUIDE.md): the sample library, your own library, and reading the
  results. [Library folders](_tools/docs/LIBRARY.md) says how to name your folders, and the
  [glossary](_tools/docs/GLOSSARY.md) explains the words the guides use. It and every tool's guide can also be read inside AstroProc, in the **Help** tab (F1).
- The guide for each tool, linked in the table above.
- [The AstroProc window](_tools/astrogui/README.md): every tab and button.
- [Developing the AstroProc window](_tools/astrogui/DEVELOPING.md): how the window finds and runs the tools, the build, and its tests.
- Questions and pictures to share: [Discussions](https://github.com/mayersjd/AstroProc/discussions).
  Bugs and ideas: [Issues](https://github.com/mayersjd/AstroProc/issues).
- To help, read [`CONTRIBUTING.md`](CONTRIBUTING.md). The most useful help is real frames from cameras
  and telescopes the project doesn't have yet. It also covers code, tests and versions; the
  [roadmap](_tools/ROADMAP.md) and the issues labelled
  [good first issue](https://github.com/mayersjd/AstroProc/labels/good%20first%20issue) are good places
  to start.
- Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately, as
  [`SECURITY.md`](SECURITY.md) says.

## Licence

AstroProc is MIT licensed (see [`LICENSE`](LICENSE)). It uses other people's data and software, each
under its own terms: [`DATA-CREDITS.md`](DATA-CREDITS.md) lists them all.

## References

1. The rule: [the pipeline interface, *Rules*](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astro-pipeline-interface.md#L219-L220). New run folders: code, [`astrocore/sessions.py`, `plan_run_folder`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L386-L389); test, [`astrocore/tests/test_run_folders.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_run_folders.py#L20). No test yet checks that input files are left unchanged (#161).
2. The sample library: code, [`sample_data/make_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/make_sample_data.py#L8-L20) and [`make_guide_images.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/make_guide_images.py#L2); test, [`sample_data/test_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/test_sample_data.py#L40).
3. The macOS download is built on GitHub's `macos-latest` runner: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/.github/workflows/release.yml#L38). That runner is arm64 (Apple M1): GitHub, [*Supported runners and hardware resources*](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
4. The Linux download is built on Ubuntu 22.04 [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/.github/workflows/release.yml#L42), so it needs that system's glibc, 2.35, or newer: Ubuntu, [libc6 in jammy (22.04)](https://packages.ubuntu.com/jammy/libc6). Debian 12 has glibc 2.36 and Fedora 36 has 2.35: the GNU C Library, [*Release process*, distribution branch mapping](https://sourceware.org/glibc/wiki/Release).
