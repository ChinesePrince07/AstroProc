# The AstroProc window

AstroProc is the window that runs every processing tool in the suite: deep sky, planets, comets,
eclipses, the Sun, the Moon, and the planner. In it you pick a tool and a folder, watch the run, check
what it found at the review points, browse the results, and keep your gear, your site and your
settings in one place. This guide goes through the window part by part.

To install AstroProc, see [Install](../docs/INSTALL.md); to get going, the
[user guide](../docs/USER-GUIDE.md). How AstroProc finds and runs the tools, how it is built, and its
tests are in [Developing the AstroProc window](DEVELOPING.md).

## The tool list

The tools AstroProc found are listed on the left, each with its version. Pick one and the tabs follow
it. A tool in red needs attention, and the Run tab says why and what to do. Usually it is one of two
things [1]:

- **Its Python is missing packages:** click **Set up environment…**. AstroProc makes the tool's `.venv`
  and installs its requirements with the one-click setup beside the tools folder, or with the
  computer's own Python if there is none.
- **It doesn't follow the shared interface yet:** it has no `info` command. See the
  [tool interface spec](../astro-pipeline-interface.md).

**A downloaded release** comes with the window but no tool set up. When AstroProc starts and some tools
have no `.venv`, it offers **Set up all tools**: one run in the queue that sets every tool up. It asks
once each time AstroProc starts; answer **Not now** to set tools up one by one later [2].

**Greyed out:** a control, setting or tab that makes no sense for what is selected is greyed, not
hidden. Hold the mouse over it for the reason [3].

## The Run tab

- **Folder:** the whole photo library, since each tool finds its own material, or one folder inside
  it. **Choose…**, for tools that offer it, lists what the tool finds there with tick boxes and each
  item's newest results; OK fills the tool's `--only` option with what you ticked [4].
- **What to run:**
  - all stages, optionally starting at a later one (`--from`);
  - pausing at the review points (`--review`, on by default);
  - one stage only;
  - **Other:** commands outside the stages, such as planetproc's `post`. Their options come from their
    `--help`.
- **Workers** and **Overwrite the newest results:** off by default, so every run makes its own folder
  and keeps the earlier ones.
- **Gear setup**, for tools that take `--gear-setup`: one of your setups from the Gear tab, or *Auto*,
  which matches each night by its camera, lens and folder.
- **Tool options:** built from the tool's `--help`, such as `--target`, `--site` or `--session`.
  Several values for one option are separated by `;`.
- **Extra arguments:** anything else, as on the command line, such as `--set finish.sky_level=0.12`.
- **The command line** that will run is shown at the bottom.

**Run now** starts the run; **Add to queue** queues it. While a run is going, **Run now** is greyed:
add the next run to the queue instead. AstroProc remembers the last choices for each tool [5].

## Review points

When a run pauses, for example deep-sky processing after sorting its frames, a yellow banner shows the
tool's message [6]:

- **Open review folder**, or **Look at it in Results:** the contact sheets, `manifest.csv` and the other
  files to check. Double-click a CSV in Results to open it in your spreadsheet program and edit it.
- **Continue** runs from the next stage, and pauses again at the next review point.
- **Continue to the end** doesn't pause again.

A gear check that disagrees pauses the same way, with what disagrees, such as "the effective focal
length is about 800 mm". **Continue** carries on with the setup.

## The Settings tab

Every setting the tool reports, with its default [7]:

- The **About** column says what each setting does, and settings with a fixed set of values are drop-down
  lists. Changed values are **bold**. **Only changed** and the filter box, which also searches the
  descriptions, help you find a setting.
- A run uses the form as it is, unsaved edits included. Only what differs from the defaults goes to the
  tool, as a `--config` file.
- **Profiles:** *Defaults*; the tool's own settings file, if it has one; and your own profiles, kept in
  AstroProc's data folder (`%APPDATA%\AstroProc\profiles\<tool>\` on Windows). **Save as…** makes a
  profile, and **Import…** turns any config file, such as one from `init-config`, into one.
- If a tool drops a setting, the profile still opens: that setting is listed and left out of runs.

## The Queue tab

- Runs go one at a time, in order; **Start queue** runs them all.
- A run that pauses for review stays *Paused* until you **Continue** it, and the queue moves on to the
  next run.
- **Run selected next**, the arrows to reorder, **Run again** and **Log**. Click a run to see its log.

Closing AstroProc stops a running job; queued runs are kept for next time [8].

## The Results tab

All results are in one place, `<photo library>/_processed`, by object and date; each run is a folder
stamped with its date, time and version [9].

- **Latest runs** lists the newest runs of every tool, newest first. When a run ends, **Show results**
  in the status bar opens its folder.
- **This run produced** says when the run was made and with which version, how many pictures it made,
  its other files, its size, and how many gear warnings it gave.
- **Thumbnails** show every picture in the folder and below it, `finished` first. Double-click one to
  view it: the mouse wheel zooms, and the arrow keys step through the pictures. Other files, CSV, JSON,
  TIFF, FITS and MP4, open in their usual program.
- **Gear** shows the gear a run used, as its tool recorded it: the setup and how it was matched, the
  image scale it gives and the one measured, each frame's focal length, and anything that disagreed
  [10]. **Open record** opens the record; **Focal lengths** opens the per-frame list.
- **Optics history** charts each gear setup's deep-sky and comet nights: star size, roundness, star
  count, sky level, the target's altitude and the Moon. Once a setup has 4 nights, its newest 2 are
  compared with the earlier ones, and a change is flagged above the chart [11].
- **A `Results` link** at the top of the AstroProc folder opens the same `_processed` folder from your
  file manager, wherever the photo library is [12].

## The Planner tab

A live view of the planner, astroplan [13]:

- The first time you open the tab, AstroProc starts the planner with your photo library and its settings
  profile, and keeps it running. It starts it again when you change the settings, or when you click
  **Restart**.
- Pick the night, the gear setups to compare, and *Offline* if you have no internet. Then use the views:
  - **What's up:** the whole night, or one moment with the time slider. A ranked table, a sky map,
    altitudes through the night, events such as meteor showers and eclipses, and the selected target's
    details. Double-click a target to plan it.
  - **Target:** a target's nights, plan, best-night chart and field with your setups.
  - **Eclipses:** the eclipses ahead, with a chart of each one you can see.
  - **Framing:** a target over a colour sky image with every setup's field; turn the camera, and set the
    panels and overlap of a mosaic. The first look at a field downloads its image; after that it is
    kept.
- **Save to library** queues the planner's ordinary command, so the result is kept in
  `_processed/_plans` like any other run.

How the planner works is in [the planner's guide](../astroplan/README.md).

## The Gear tab

Your gear, in one file every tool reads [14]:

- **Cameras, Optics, Accessories, Filters and Mounts:** pick a model from the built-in list and press
  **Add**, or **Add custom** and type the numbers in. The list holds 193 cameras, 78 telescopes and
  lenses, 37 accessories, 23 filters and 25 mounts, each with the page its numbers came from [15].
  Editing a built-in entry's numbers makes them yours.
- **Filters** take a pass band and an optical density or transmission; a line under the form says what
  the filter passes and how much light.
- **Setups:** a camera, a telescope or lens, accessories and a mount, with the focal length, focal ratio,
  image scale and field they give.
  - Leave setups unlocked and the tools match each capture themselves.
  - **Lock to this camera** on one telescope setup per camera forces it for that camera's frames that
    have no lens focal length, such as a camera on a telescope.
  - **Move up** and **Move down** (Alt+Up, Alt+Down) set the order of the pick lists, which also decides
    between two lens setups that fit a frame equally well.
  - **Mirrored** marks a setup with a star diagonal.
- **Folders:** every capture under a folder uses one setup, when the automatic match would be wrong.
- **Save** checks the file and lists anything to fix. Renaming a camera or optic keeps the setups pointing
  at it.

## The Site tab

Where you observe from, in one file every tool reads; it isn't part of the repository [16]:

- Keep as many sites as you observe from, with *Add site*, *Remove site* and the arrows to reorder. Each
  has a name, latitude and longitude (degrees; south and west negative), height and time zone (a name
  such as `Europe/London`, an offset such as `UTC-5`, or `local`).
- Eclipse processing picks the site nearest the frames' GPS, within 25 km; every other tool uses the
  first in the list, so put your main site first [17].
- **Lock to this site** makes every tool use that one.
- A site in a tool's settings profile, or given for one run, still wins.
- **Save** checks the values first and lists anything to fix.

## The Help tab and the tour

**The Help tab (F1)** shows the guides and every tool's README and changelog, readable without the
internet. Links between pages open in the reader, with **Back** and **Forward**; **Find** searches the
open page. The Run tab's **README** button opens the selected tool's guide here [18].

**The first-run tour** shows you around the window, one part at a time, the first time AstroProc starts.
Its last step offers **Try the sample**: a copy of the sample library is processed in AstroProc's own
folder, with the sample's gear and site, so your photo library, gear and site aren't touched. **Take the
tour** in the Help tab shows it again [19].

## The progress and the log

At the bottom: the stage chips, the progress bar, the warnings and the full log. Every run's log is kept
in AstroProc's data folder (`%APPDATA%\AstroProc\runs\<id>\` on Windows), with the exact settings and
command used [20].

**Bug report**, beside the log and in the Queue tab, zips one run for a GitHub issue: its log, its
settings, the reports it wrote, and the versions [21].

- **Taken out:** your folders, user and computer names, and your site, with everything worked out from
  it, such as the Sun's position.
- **Kept:** folder and file names inside the library, dates and times, and gear.
- **Not included:** photos, results, and the gear and site files.

**Nothing is sent**: you attach the zip yourself. No check catches everything, so look through it first.

## Check setup

**Check setup**, in the toolbar, checks what a run quietly depends on and names the fix for each problem
[22]:

- **Tools:** each tool's `.venv`, its Python version, that every requirement loads, and that the tool
  starts.
- **Plate solving:** ASTAP and a star database. These are optional, so their absence is only a warning.
- **Disk and library:** that results can be written, and the free space: a warning under 20 GB, a problem
  under 2 GB.
- **Gear and site:** both files read and valid, with at least one setup and one site.
- **Online services:** VizieR, NASA SkyView, CDS hips2fits, JPL Horizons and the Small-Body Database, and
  Helioviewer, each asked with the Python of the tool that uses it. Untick **Check online services** to
  skip them.

**Copy report** puts the results on the clipboard; it holds folder paths, never your site. Nothing is
changed or installed. The same check runs without the window, from the `_tools` folder:

| System | Command |
|---|---|
| Windows | `doctor.bat` |
| macOS and Linux | `./doctor.sh` |

## AstroProc settings

In the toolbar: the photo library, the tools folder, a different Python for one tool if needed, and the
**UI scale**, from 80 % to 200 %, which makes everything bigger or smaller together. The UI scale applies
when AstroProc starts again, and it offers to restart [23].

**About AstroProc**, in the menu beside **Help**, shows AstroProc's version, each tool's version, the
licence, and links to the guides.

## Keyboard

**Ctrl+Enter** runs the Run tab's run now, and **Ctrl+Shift+Enter** adds it to the queue, from any tab.
**Ctrl+1** to **Ctrl+8** go to the tabs, **F5** reloads the tools, **Ctrl+,** opens AstroProc settings,
and **F1** the Help tab. The full list is in the
[UI style guide](../docs/UI-STYLE-GUIDE.md#keyboard-and-accessibility).

## Limits

- **One run at a time,** since processing is memory-heavy. The Planner's live process is separate and
  light.
- **Closing AstroProc stops a running job.** Queued runs are kept.
- If something goes wrong on your system, the error is shown and saved in `crash.log` in AstroProc's data
  folder.

## References

1. Code: [`astrogui/core/discovery.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
2. Code: [`astrogui/ui/main_window.py, offer_setup_all`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/main_window.py#L407). Test: [`astrogui/tests/release_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/release_check.py).
3. Test: [`astrogui/tests/grey_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/grey_check.py).
4. Code: [`astrogui/core/choose.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/choose.py). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
5. Code: [`astrogui/ui/run_panel.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/run_panel.py) and [`astrogui/core/jobs.py, build_args`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/jobs.py#L146). Tests: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py) and [`astrogui/tests/grey_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/grey_check.py).
6. Code: [`astrogui/ui/queue.py, continue_job`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/queue.py#L123) and [`astrogui/ui/progress_panel.py, the banner`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/progress_panel.py#L134). Test: [`astrogui/tests/audit_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/audit_check.py).
7. Code: [`astrogui/ui/settings_panel.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/settings_panel.py) and [`astrogui/core/profiles.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/profiles.py). Tests: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py) and [`astrogui/tests/columns_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/columns_check.py).
8. Code: [`astrogui/ui/queue.py, QueueController`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/queue.py#L22). Test: [`astrogui/tests/audit_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/audit_check.py).
9. Code: [`astrogui/core/runs.py, find_runs`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/runs.py#L81) and [`astrogui/core/runs.py, summarize`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/runs.py#L120). Test: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/results_check.py).
10. Code: [`astrogui/core/gearinfo.py, summary`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/gearinfo.py#L232). Test: [`astrogui/tests/gearinfo_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/gearinfo_check.py).
11. Code: [`astrocore/history.py, RECENT and MIN_EARLIER`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/history.py#L56) and [`astrogui/core/historylib.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/historylib.py). Test: [`astrogui/tests/history_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/history_check.py).
12. Code: [`astrogui/core/resultslink.py, ensure`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/resultslink.py#L55). Test: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/results_check.py).
13. Code: [`astrogui/core/live.py, LiveClient`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/live.py#L27). Test: [`astrogui/tests/planner_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/planner_check.py).
14. Code: [`astrogui/core/gearlib.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/gearlib.py) and [`astrogui/ui/gear_panel.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/gear_panel.py). Tests: [`astrogui/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/gear_check.py) and [`astrogui/tests/rename_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/rename_check.py).
15. Data: [`astrocore/data/gear_db.json`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/data/gear_db.json), counted on this page's pinned commit.
16. Code: [`astrogui/core/sitelib.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/sitelib.py) and [`astrocore/site.py, validate_all`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/site.py#L119). Test: [`astrogui/tests/site_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/site_check.py).
17. Code: [`astrocore/site.py, MATCH_KM`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/site.py#L42) and [`eclipseproc/site.py, _match_km`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/site.py#L62).
18. Code: [`astrogui/core/helpdocs.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/helpdocs.py). Test: [`astrogui/tests/help_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/help_check.py).
19. Code: [`astrogui/core/tour.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/tour.py). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/tour_check.py).
20. Code: [`astrogui/core/jobs.py, Job`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/jobs.py#L36). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
21. Code: [`astrogui/core/bundle.py, make_bundle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/bundle.py#L180) and [`astrogui/core/scrub.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/scrub.py). Test: [`astrogui/tests/bundle_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/bundle_check.py).
22. Code: [`doctor.py, DISK_FAIL_GB and DISK_WARN_GB`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/doctor.py#L51) and [`astrogui/core/doctor.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/doctor.py). Test: [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/doctor_check.py).
23. Code: [`astrogui/ui/common.py, UI_SCALES`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/ui/common.py#L222). Test: [`astrogui/tests/polish_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/polish_check.py).
