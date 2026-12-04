# AstroProc's window pictures

SVG icons in the family of the app icon (`astrogui/icons`): navy, periwinkle and gold. `ui/look.py`
loads them; when one is missing or can't be drawn, the window shows the character it used before
(the emoji or arrow), so nothing is ever left blank. The spec bundles this folder into the program.

| Folder | What | Used by |
| --- | --- | --- |
| `tools/` | one round badge per tool category (256 grid): `planning`, `comet`, `deep-sky`, `eclipse`, `lunar`, `planetary`, `solar`; `other` for a tool of another kind, `attention` for a tool that can't run | the tool list, the Run tab's title, the Help list's headings, the Planner's tabs |
| `ui/` | small line icons (24 grid): arrows (`up`, `down`, `left`, `right`), marks (`star`, `check`, `warn`), the toolbar (`reload`, `folder`, `settings`, `doctor`, `help`, `info`, `book`), the main tabs (`run`, `sliders`, `queue`, `results`, `frame`, `camera`, `site`) and the Gear tabs (`setup`, `camera`, `telescope`, `accessory`, `filter`, `mount`) | buttons, tabs, lists |
| `status/` | a run's status as a coloured dot (24 grid), in the colours of `STATUS_COLOUR`: `queued`, `running`, `done`, `paused`, `resumed`, `nothing`, `failed`, `cancelled` | the Queue list, status lines |
| `empty.svg` | a faint aperture outline | the message an empty list shows (`EmptyOverlay`) |

How to draw a new one (grid, strokes, colours): the [UI style guide](../../../../docs/UI-STYLE-GUIDE.md#icons-and-pictures).

A new tool category gets its icon by adding `tools/<name>.svg` and a line in `look.TOOL_ART`.
