# AstroProc's icon

A telescope aperture (pale blades round a dark star field, one bright star) with an "AP" badge, in navy,
periwinkle and gold. The light blades against the dark opening keep the lens readable at 16-32 px. The SVG files are the sources; the others are made from them.

| File | Used by |
| --- | --- |
| `AstroProc.svg` | the icon (256 x 256 grid); Linux's scalable size |
| `AstroProc-small.svg` | the same without the badge, for 16 and 20 px, where "AP" can't be read |
| `AstroProc-macos.svg` | the icon on a rounded-square tile, as macOS expects (1024 grid, 824 px tile) |
| `AstroProc.ico` | the Windows program (`astrogui.spec`) and the desktop shortcut to the launcher script: 16, 20, 24, 32, 40, 48, 64, 128, 256 px (16 and 20 from `AstroProc-small.svg`) |
| `AstroProc.icns` | the macOS bundle (`astrogui.spec`): 16 to 1024 px from `AstroProc-macos.svg` |
| `linux/astroproc-N.png` | the Linux application menu: setup copies them into `~/.local/share/icons/hicolor` (16 px from `AstroProc-small.svg`) |

A changed `.ico` or `.icns` counts as a change to AstroProc, so setup rebuilds the program. To remake
them after editing an SVG, render each size (for example `rsvg-convert -w 32 -h 32 AstroProc.svg -o 32.png`)
and pack the PNGs with Pillow: `Image.save("AstroProc.ico", sizes=..., append_images=...)`, and the same
for `.icns`.
