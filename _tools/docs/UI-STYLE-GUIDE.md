# AstroProc UI style guide

How the AstroProc window looks and behaves, for anyone changing it. It describes what the code already
does; when you add a new pattern, add it here in the same pull request. The values live in code, not
in this file: [`ui/common.py`](../astrogui/astrogui/ui/common.py) (theme, colours, layout helpers),
[`ui/look.py`](../astrogui/astrogui/ui/look.py) (pictures) and [`ui/art/`](../astrogui/astrogui/ui/art/README.md)
(the icon files). `tests/look_check.py` checks that every colour in the tables below is still in the code.

## Principles

1. **Nothing makes the window grow.** A label, a path or a message after a run must never widen the
   window or push it past the screen. Long text wraps or shortens with "…" (see [Layout](#layout)).
2. **Grey out, never hide.** A control that doesn't apply to what is selected stays where it is, greyed,
   with one line on hover saying why (`set_applies`).
3. **No blank views.** An empty list, table or picture says what will appear there and what to do next
   ([Empty, loading and error states](#empty-loading-and-error-states)).
4. **Say what to do next.** Every problem shown (a tool that can't run, a missing file, a failed run)
   ends with what the user can do about it.
5. **Never colour alone.** A colour always comes with a word or an icon (a status is a coloured icon and
   its name), so it reads in greyscale and for colour-blind users.
6. **Every picture has a fallback.** If an icon is missing or can't be drawn, the control shows the
   character or text it would have had, never an empty button.
7. **It fits at the smallest size.** Every tab works at the minimum window (720 x 460) and at every UI
   scale from 80 to 200 %.

## Colour

A dark theme (Qt's Fusion style with AstroProc's palette, set in `apply_dark_theme`). The brand colours
come from the app icon.

### Surfaces and text

| Use | Colour | Where it is set |
| --- | --- | --- |
| Base: fields, lists, tables | `#1E2127` | palette `Base` |
| Window and alternate rows | `#262A32` | palette `Window`, `AlternateBase` |
| Buttons, tooltips | `#30353E` | palette `Button`, `ToolTipBase` |
| Group box and toolbar borders | `#454B55` | stylesheet |
| Tooltip border, toolbar hover border | `#50565F` | stylesheet |
| Toolbar button hover | `#3A4150` | stylesheet |
| Text | `#DEE2E8` | palette `Text`, `WindowText`, `ButtonText` |
| Muted text: hints, sub-lines, empty views | `#9AA5B1` | `QLabel#muted`, `#subtitle`, `#empty` |
| Disabled text | `#787D85` | palette, `Disabled` group |
| Placeholder text | `#828892` | palette `PlaceholderText` |

### Brand

| Use | Colour | Notes |
| --- | --- | --- |
| Selection (lists, tables, text) | `#4A55B5` | palette `Highlight`, the icon's indigo; white text on it |
| Main button (one per view) | `#4F5BC4` | `QPushButton#primary`; hover `#5D69D2`; disabled `#3A4250` with `#8A919C` text |
| Links | `#9AA6F2` | palette `Link`, the icon's periwinkle |
| Gold | `#F2B84B` | the icon's rim and star. In pictures only, never for text or a control's background |
| Navy | `#141A3C` | the icon's disc. In pictures only |

### Meaning

These colours mean one thing each. Don't use them for decoration.

| Meaning | Colour | Used for |
| --- | --- | --- |
| Done, OK | `#4CC38A` | `STATUS_COLOUR["done"]`, the ✔ icon |
| Running | `#4EA1FF` | `STATUS_COLOUR["running"]` (a status, not the brand accent) |
| Warning, paused for review | `#F0B429` | `STATUS_COLOUR["paused"]`, `WARN_COLOUR`, the warning banner's border |
| Error, failed | `#EF5350` | `STATUS_COLOUR["failed"]`, the error banner's border, a setting that won't parse |
| A tool that can't run (list text) | `#EF9A9A` | the tool list |
| Queued, nothing to do | `#9AA5B1` | `STATUS_COLOUR["queued"]`, `["nothing"]` |
| Cancelled, continued | `#8F9BB3` | `STATUS_COLOUR["cancelled"]`, `["resumed"]` |
| Warning banner background | `#4A3B12` | `QFrame#banner` |
| Error banner background | `#4A1E1E` | `QFrame#errorbanner` |

The statuses' words are `STATUS_TEXT`; show a status with `status_html()` (its icon and coloured word)
or, in a list, the status icon (`look.status_icon`) beside the word.

In code, take a colour from `common.py`, never a new hex: `STATUS_COLOUR`, `NAVY`, `PERIWINKLE`, `GOLD`,
`LOG_COLOUR`, `CHART_SERIES`, `CHART`, and for a stylesheet or rich text `MUTED`, `DISABLED_TEXT`, `ATTENTION`
(a tool that can't run) and `SURFACE` (`window`, `button`, `border`, `hover`). `tests/look_check.py` fails on a
hex colour anywhere else in `ui/`. Check setup's results, the Gear and Site problem lines and the
Planner's status line use the same status colours.

### Progress and stages

| Part | Colour | Notes |
| --- | --- | --- |
| Progress bar | the run's status colour | running `#4EA1FF`, paused `#F0B429`, done `#4CC38A`, failed `#EF5350` (full); its text navy on the bar |
| Stage chip, running / done / failed | the status colour, navy text | `CHIP` in `progress_panel.py` |
| Stage chip, not run yet | `#3A4150`, text `#9AA5B1` | |
| Stage chip, skipped | `#262A32`, text `#787D85` | |
| Stage chip, cancelled (the stage it stopped in) | `#8F9BB3`, navy text | "Cancelled here" |

A run shown from its log (clicked in the Queue) colours its chips from the log's stages, as a live run
does.

### Logs

The run log is monospaced, 0.9 x the base size (`scaled_font(mono=True, rel=0.9)`), and so are the
Planner's text boxes.

| Line | Colour | `LOG_COLOUR` |
| --- | --- | --- |
| An error (`ERROR`, stderr) | `#EF9A9A` | `"error"` |
| A milestone (`Run finished`, `Finished:`, `PAUSED`), bold | `#9AA6F2` | `"milestone"` |
| A heading (`###`, `==`), bold | `#DEE2E8` | `"heading"` |
| The command line (`> …`) | `#8F9BB3` | `"command"` |
| A warning and its items | `#F0B429`, a bullet and a hanging indent | `WARN_COLOUR` |

### Charts

Charts (the optics history) are pictures, so the brand colours may be data colours there.

| Part | Colour | Where |
| --- | --- | --- |
| Data series, in this order | `#9AA6F2`, `#F2B84B`, `#E8E4FF`, `#8F9BB3` | `CHART_SERIES`; a tool keeps its colour |
| Axes and their labels | `#9AA5B1` | `CHART["axis"]` |
| Grid | `#30353E` | `CHART["grid"]` |
| Legend and other text | `#DEE2E8` | `CHART["text"]` |
| A reference line (dashed) | `#8F9BB3` | `CHART["reference"]` |

The legend names tools by title ("Deep-sky processing"), as the tool list does.

## Text

- **One base size**, `BASE_POINT_SIZE` (10 pt) on every system; Qt's own defaults differ by platform.
  Bigger or smaller text is a multiple of it: `scaled_font(rel=...)` (the Help reader is 1.1 x, the log
  and the command line are `mono=True`, 0.9 x). Never set a size in pixels. The user's UI scale (80-200 %) applies on top.
- **Titles**: `QLabel#title`, 15 pt bold (the Run tab's tool name, the About box). One per view.
- **Section headings in a panel**: bold label text (`<b>Your setups</b>`), or a `QGroupBox` title for a
  group of fields.
- **Secondary text**: `muted()`; it wraps and is `#9AA5B1`.

### Writing

- Plain sentences that say what happens and what to do: "Nothing queued yet. In the Run tab, pick a
  tool and press Add to queue." Talk to the user as "you".
- Name controls as they are labelled, in bold in rich text: **Run now**, **Check setup**.
- Labels and buttons in sentence case: "Add to queue", "Open results folder", "Move up".
- A button that opens a dialog or asks for more ends with "…" (one character): "AstroProc settings…",
  "Set up environment…", "Choose…". A status that is in progress ends with it too: "Finding tools…".
- No "Please", no "Error:" or "Warning:" prefixes (the colour and icon say it), no exclamation marks.
- A tooltip is one or two sentences on what the control does, with its shortcut in brackets:
  "The user guide and every README, inside AstroProc (F1)". A greyed control's tooltip says why it is
  greyed ("Select a run in the list first.").
- Spelling: British in user-facing text and docs (colour, licence, behaviour, polariser), as the existing
  text is. Qt's own names (`setColor`) stay as they are.

### Names of things

- **A tool** by its title ("Planetary processing"); its folder name (`planetproc`) only where it is what
  you type or look for: the tool list's second line, tooltips, file paths.
- **A run** by `Job.describe()`: the tool's title, what it does when that isn't a plain run, where a
  continued run starts, and the folder ("Planetary processing, from process · Astrophotography").
  `describe(long=True)` is the full form for a tooltip. Not "run (review)" or other command-line words.
- **A setting** by `setting_label()` ("Maximum gap (s)" for `max_gap_s`); the key stays in its tooltip
  and the filter finds both. A true/false setting is **Yes** / **No**, in the Value and the Default column.
- **A tool option** by `OptionSpec.label` ("Output folder" for `--output-dir`), its placeholder by
  `OptionSpec.hint` (what it is for, or the format such as YYYY-MM-DD; not a bare DIR or NAME).
- **A choice** stored as a code ("dslr", "filter_wheel") by its words ("DSLR", "Filter wheel"): the list
  shows the words and keeps the code as the item's data.
- **A profile** by `Profile.display`: a settings file in the tool's folder is "Tool folder settings".
- **A setting in a message** by its section and name: "Stack: Sigma", not `stack.sigma`.
- A list setting shows as "natural, eye" (and can be typed so); JSON with brackets only when an item has a
  comma or a bracket in it.

### Numbers and units

- A count agrees with its number: "1 filter", "2 filters" (`count()` in `gear_panel.py`).
- Units with their symbol: "°" not "deg", "×" between sizes ("1920 × 1080"), "µm", "s". A space between
  a number and its unit ("2.8 µm", "40 %"), none before "°" ("12°").
- Times as 2026-01-10 00:26 (ISO date, 24-hour clock, no seconds), in the Queue too.
- Percent with a space ("85 %"), and a mosaic as "2 × 1" on screen (the tool still gets "2x1").

### Text from the tools

The window shows what the tools say (descriptions, option help, review and error messages) but tidies
it for a window user:

- A review message loses its command line ("then resume with: …", a gear check's "continue with: …"), which
  **Continue** does instead, and keeps what the tool says after it (`review_text()`); it starts with a capital.
  A gear check says "To use this gear anyway, press Continue".
- A tool's own prefix on a message ("eclipses: …") is taken off.
- Windows paths in a tool's text (`Cameras\`) use this system's separator.
- A long description shows about two lines with **More…** (ending at a sentence when one ends early
  enough).
- A tool's error says what is wrong; the window's box under it says what to do (not both saying it).
- An option's placeholder is a format as it is (YYYY-MM-DD, HH:MM); a bare name in capitals (ID, LIMIT) is
  replaced by the start of its help. `--out` is "Results folder" (or "Result file").

### Message boxes

- The **title** is what you were doing, in sentence case: "Save gear", "Delete profile", "Cancel run",
  "Open results folder". Not the tab's name alone ("Gear").
- The **text** says what happened, then what to do; a question ends in "?" and its buttons answer it.
- A **name** in the text is in curly quotes: “Planetary processing, from process”, “My Ha”.
- Prefer a line in the window (a banner, a hint, a greyed control's reason) to a message box when the
  user doesn't have to answer.

## Layout

The window's minimum is `MIN_WINDOW` (720 x 460) and it is told not to raise it; `fit_to_screen` keeps
every window on a screen and no bigger than it. Use these helpers from `common.py` instead of the
plain Qt widget wherever the text or the number of items can grow:

| Instead of | Use | Why |
| --- | --- | --- |
| a `QHBoxLayout` of buttons | `FlowLayout` / `flow_row()` (`FlowLayout(right=True)` for a row that ends in the main button) | wraps onto a second line instead of making the tab wider than its area |
| a word-wrapped `QLabel` | `WrapLabel` / `muted()` | a plain label is never narrower than its longest word |
| a one-line `QLabel` for a message or path | `ElidedLabel` | shortens with "…", full text in the tooltip |
| a path in a wrapped label | `breakable(path)` | lets a path with no spaces break after each slash |
| a `QCheckBox` with long text | `WrapCheckBox` | a check box's text never wraps |
| a `QComboBox` with long entries | `relax_combo(combo)` | doesn't insist on its longest entry's width |
| a `QTabWidget` for panels | `ScrollTabs.addPanel()` | a tall tab scrolls instead of being squeezed |
| header resize modes on a table or tree | `adjustable_columns(view, key, defaults)` | draggable columns, remembered |

- **Sections**: `QGroupBox` with a short title ("What to process", "What to run"); fields in a
  `QFormLayout`, labels on the left, each ending with a colon ("Folder:", "Name:"). A hint under a form goes
  under it in the group's own layout, not as a form row (a row gave it a blank band above).
- **Splitters** between a list and its details, and between the tabs and the run panel. Where hiding a
  side would lose something (the run panel, Check setup's details, the Planner's picture) they can't be
  dragged shut (`setCollapsible(i, False)` / `setChildrenCollapsible(False)`).
- **Dialogs** set their own size before `fit_to_screen` (`self.resize(w, h)`): a dialog with a parent
  starts at about 100 x 30. A dialog whose height depends on its contents takes
  `max(minimum, int(self.sizeHint().height()))`, so its rows are never squeezed.
- **The mouse wheel** doesn't change a drop-down, number box or slider until it is clicked into
  (`WheelGuard`, installed for the whole app); nothing to do per field.
- **The run panel** scrolls when the window is short instead of taking the room from the tabs: it sits
  in a scroll area that can shrink to about 140 px, and its log keeps three lines.

## Controls and states

- **One main button per view**, `setObjectName("primary")`: **Run now**, **Start queue**, **Continue** (a
  run paused for review). Everything else is a plain button.
- **Greyed controls** use `set_applies(widget, on, reason)`, never `setEnabled(False)` alone and never
  `hide()`. A **Save** whose check would refuse is greyed while the problems are listed ("Fix the problems
  listed at the bottom first."), not clickable only to say no.
- **Clear finished** in the Queue keeps runs paused for review: they are waiting for **Continue**.
- **Arrows and marks** are icons, not characters: `look.decorate(button, "up", "Move up", "▲")` (the last
  argument is the fallback). Arrow-only buttons get a tooltip saying what they move.
- **Banners**: `QFrame#banner` (amber) for something about the current run, such as a pause for review;
  `QFrame#errorbanner` (red) for a problem that stops you: a failed run (with **Run again**) and the Run
  tab's box for a tool that can't run. Each says what happened and what to do.
- **The first-run tour** (`ui/tour.py`, its steps in `core/tour.py`) is the one overlay: the window dimmed
  (black at `TOUR_DIM_ALPHA`) but for the part a step talks about, ringed in periwinkle, and a card beside it
  (`QFrame#tourcard`: the button surface `#30353E`, a periwinkle border) with the step count, a title, a few
  sentences and a link to the docs site. **Next** is the main button, **Try the sample** on the last step. Keep
  a step to two or three sentences: the card's text scrolls rather than grow past the window, but the docs
  page is the place for detail. A new step raises `TOUR_VERSION` (see `core/tour.py`).
- **Continued runs** fold under the run they continue in the Queue: one row per run, its earlier parts
  under it.
- **Lists of tools** show the tool's icon at 32 px beside two lines: its title, then its folder name and
  version (or "needs attention").

## Icons and pictures

All pictures are SVG, in the app icon's family: navy, periwinkle and gold on dark. Load them with
[`ui/look.py`](../astrogui/astrogui/ui/look.py); every loader returns `None` when the file is missing or
can't be drawn, and the caller keeps its text.

| Family | Folder | Grid | Shown at | Loader |
| --- | --- | --- | --- | --- |
| App icon | `astrogui/icons` ([README](../astrogui/icons/README.md)) | 256 (macOS: 1024 tile) | window, About (96 px) | `look.app_icon()` |
| Tool badges | `ui/art/tools` | 256 | tool list and Run title 32 px, Help list, Planner tabs | `look.tool_icon(tool)` |
| Line icons | `ui/art/ui` | 24 | toolbar 18 px, tabs and buttons 16 px | `look.icon(name)` |
| Status dots | `ui/art/status` | 24 | Queue list, status lines 14 px | `look.status_icon(status)` |
| Empty view | `ui/art/empty.svg` | 96 | empty lists 64 px | `EmptyOverlay` |

### Drawing a new icon

- **Line icons** (24 grid): strokes `#D5DAF5`, 2 px (arrows 2.6), round caps and joins, about 2 px of
  margin. One accent at most, periwinkle `#9AA6F2` or gold `#F2B84B`; navy `#141A3C` only for a mark
  inside a filled shape. No text. It must read at 16 px: check it at 16 and 24.
- **Tool badges** (256 grid): a navy disc (`#141A3C`, r 122), a gold rim (`#F2B84B`, r 111, 12 wide), a
  dark sky (`#070920`, r 100), and one bold motif in periwinkle `#9AA6F2`, gold or pale `#E8E4FF`. It must
  read at 20 px: one shape, no fine detail. The `attention` badge is the only one with an amber rim.
- **Status dots** (24 grid): a filled circle in the status's colour from `STATUS_COLOUR`, with a navy mark.
- Mirror an icon that exists before drawing a new one; keep the set small.

### Adding one

1. Put the SVG in the right `ui/art` folder (a new tool category: `tools/<name>.svg` and a line in
   `look.TOOL_ART`).
2. Load it through `look` and keep a fallback.
3. Add it to the table in [`ui/art/README.md`](../astrogui/astrogui/ui/art/README.md).
4. Run `tests/look_check.py`: it fails if any picture in `art/` doesn't draw. The spec bundles the whole
   folder, and `AstroProc --selftest` checks that the built program can draw them.

The app icon itself is in `astrogui/icons`; its README says how its `.ico`, `.icns` and Linux PNGs
are made. A changed `.ico` or `.icns` rebuilds the program at the next setup.

## Keyboard and accessibility

| Keys | Does |
| --- | --- |
| F1 | Help (the user guide) |
| F5 | Reload tools |
| Ctrl+, | AstroProc settings |
| Ctrl+Enter | Run now (the Run tab's run, from any tab) |
| Ctrl+Shift+Enter | Add to queue |
| Ctrl+1 … Ctrl+8 | the main tabs, in order (shown in each tab's tooltip) |
| Alt+Up / Alt+Down | move the selected gear setup |
| Left / Right | the previous / next picture in the picture viewer; the previous / next step of the tour |
| Esc | close the tour (Skip tour) |

- A new shortcut goes in this table and in the control's tooltip, in brackets.
- Every control has a name a screen reader can say: its text, or for an icon-only button the name
  `look.decorate()` gives it (`look.ACCESSIBLE`: "Move up", "Previous"…), and a tooltip.
- Enter in a dialog's text box doesn't close the dialog unless that box is the dialog's question:
  the Choose… filter moves to the list; buttons beside it are `setAutoDefault(False)`.
- Never rely on colour alone (principle 5); a status always has its word or icon.

## Empty, loading and error states

- **An empty list or table**: `EmptyOverlay(view, text)` draws the faint aperture and one line in its
  middle; `set_text("")` hides it. Set its text when the view is built (before anything fills it) and
  again whenever it is refilled.
- **A panel with nothing to show**: `empty_state(text)` in place of its contents (the Settings tab for a
  tool without settings).
- **A picture pane**: `ImageView("… appears here")`; it shows the hint whenever there is no picture.
- **The wording**: what is missing, then what to do: "No setups yet. Add your camera and telescope or
  lens in their tabs, then press New setup to put them together."
- **Loading**: say what is happening, with "…": "Finding tools…", "Checking…". Work that takes more
  than a moment runs off the window's thread; the window stays usable.
- **A tool that can't run**: its list entry in `#EF9A9A` with the attention badge, and the Run tab's
  error box saying why and what to do.
- **A failed run**: the red banner in the run panel says in which stage, the tool's reason, what to do,
  and has **Run again**, which runs exactly the same choices again (gear setup and site included:
  `Job.again()`).
- **A run that found nothing to process**: the amber banner says where it looked, what the tool looks for, and
  to check the folder.
- **No photo library yet** (the first start): the Run tab says so with **Choose library…**; Results says so
  and greys what needs one. The Planner works meanwhile, its caches in AstroProc's own folder.
- **A filter that matches nothing** says so in the view ("No setting matches “sigma”…").

## Checklist for a UI change

- [ ] Uses the colours, helpers and icons above; nothing new hard-coded that one of them covers.
- [ ] Works at the minimum window and at 80 % and 200 % UI scale (`tests/fit_check.py`,
      `tests/polish_check.py` check the tabs).
- [ ] Greyed controls say why (`tests/grey_check.py`); empty views say what to do.
- [ ] Names, numbers and messages follow [Text](#text); a message box's title says what you were doing.
- [ ] A new shortcut is in [Keyboard and accessibility](#keyboard-and-accessibility) and its tooltip; an
      icon-only button has a name (`look.decorate`).
- [ ] New pictures draw and have fallbacks (`tests/look_check.py`).
- [ ] Before and after screenshots in the pull request.
- [ ] A changelog fragment in `astrogui/changes/`; the window's README if something visible changed; this
      guide if you added a pattern.
