# Reading P&IDs reliably

## Order of work for each sheet

1. **Overview first.** Open `pNN/overview.png`. Note the drawing number, title, revision and the
   main flow direction. Read the notes and the legend if there is one: they define the symbols and
   tag format for this plant.
2. **Tiles in order.** Read every `tile_rRcC.png`, left to right, top to bottom. Tiles overlap by
   about 15%, so items at the edges appear twice. That is expected: record each item once.
3. **Follow lines across tile edges.** When a line leaves a tile, note where it exits and pick it up
   on the neighbouring tile before deciding where it goes.
4. **Write the extraction file** (format in `extraction_schema.md`), then build and review.

## Symbols (ISA 5.1 style)

| Symbol | Meaning |
|---|---|
| Plain circle | Field-mounted instrument |
| Circle with a horizontal line | Panel or control room mounted |
| Circle inside a square | Shared display / DCS function (dashed line through the middle: not normally accessible) |
| Diamond | Interlock or logic (I-, IS-), often BMS or SIS |
| Hexagon | Computer function |
| Two triangles tip to tip (bow-tie) | Valve; dome on top = diaphragm actuator (control valve); box with S = solenoid (on/off, shutdown) |
| Bow-tie with one side filled | Check valve |
| Two short parallel bars across a line | Orifice plate (flow element) |
| Small square marked T on a condensate line | Steam trap |
| Circle with a tangent outlet and a base | Centrifugal pump |
| Solid line | Process line |
| Dashed line | Electrical / instrument signal |
| Line with small circles or crosses | Pneumatic or software link (check the legend) |

## Tag letters

First letter = what is measured (F flow, T temperature, P pressure, L level, A analysis, B flame,
X on/off, H hand). Following letters = what the device does (T transmitter, I indicator,
C controller, V valve, E element, A alarm, S switch). `FF` = flow ratio, `PD` = differential
pressure. Examples: FFIC = flow ratio indicating controller, PDI = differential pressure
indicator, LAL = level alarm low.

## Confidence rules

| Score | Use when |
|---|---|
| 0.95 | Tag and symbol are both clear, connection is drawn end to end |
| 0.85 | Clear, but one part was inferred (an untagged valve, a line crossing a tile edge) |
| 0.75 | The connection is implied by a note, label or off-page text rather than drawn |
| 0.5 | Partly legible: a tag digit or the symbol type is a best guess |
| 0.3 | Placeholder: you know something is there but cannot read it |

Anything at 0.75 or below also gets an `uncertain` entry with the reason.

## Scanned drawings

`prepare.py` straightens, flattens the lighting and sharpens scans, and renders them at 300 dpi.
If a tile is still hard to read:

- re-run with a finer grid, for example `--grid 5x4`, and read only the difficult tiles again;
- crop a single area yourself with Pillow at full resolution;
- never fill in a missing digit from a neighbouring tag. Use confidence 0.5 and an `uncertain` entry.

## What does not belong in the graph

Revision clouds, hold notes, dimension lines, title block text and North arrows. Record holds and
revision clouds as `uncertain` entries if they touch an item.
