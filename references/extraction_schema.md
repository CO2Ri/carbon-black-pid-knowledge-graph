# Extraction file format

Write one JSON file per drawing sheet into `extraction/`, named after the drawing number
(for example `extraction/CB-PID-101.json`). `build_graph.py` merges every file, so a tag that
appears on two sheets becomes one node. A full worked example is in
`examples/extraction/CB-PID-101.json`.

```json
{
  "drawing": {"number": "CB-PID-101", "title": "...", "rev": "A", "sheet": 1, "file": "...", "notes": ["..."]},
  "nodes": [ ... ],
  "edges": [ ... ],
  "lines": [ ... ],
  "loops": [ ... ],
  "interlocks": [ ... ],
  "uncertain": [ ... ]
}
```

## nodes

| field | required | meaning |
|---|---|---|
| `tag` | yes | Tag exactly as drawn: `R-101`, `FFIC-101`, `XV-202`. Untagged items get a made-up id that says what they are, e.g. `CHK-P101A`, `MV-FO101-1`, `ST-E101`. Off-page connectors use their label, e.g. `HOT COMBUSTION AIR`. |
| `kind` | yes | `equipment`, `instrument`, `valve`, `connector` (off-page, battery limit, utility header) or `interlock`. |
| `type` | for equipment and valves | Equipment: `tank`, `pump`, `heat exchanger`, `reactor`, `bag filter`, `dryer`, `pelletiser`, `silo`, `blower`, `air preheater`, `boiler`, `strainer`, `cyclone`... Valves: `control valve`, `shutdown valve`, `check valve`, `manual gate valve`, `manual globe valve`, `relief valve`, `steam trap`, `rupture disc`. |
| `service` | recommended | What it does, in plain words. |
| `location` | instruments | `field`, `DCS`, `PLC`, `local panel`, `SIS` (from the bubble style: plain circle = field, circle in square with a line = DCS/shared display, diamond = interlock/logic, hexagon = computer). |
| `line` | valves, inline elements | Line number the item sits on. |
| `attrs` | optional | Anything else worth keeping: `size`, `material`, `actuator`, `fail_position` (FO/FC/FL), `set_pressure`, `rating`, `zones`, `lining`. |
| `confidence` | yes | 0–1. See the confidence rules in `reading_pids.md`. |
| `where` | recommended | Tile or grid reference where it was read, e.g. `r1c2`. Helps the reviewer find it. |

## edges

| `rel` | from → to | use for |
|---|---|---|
| `FLOWS_TO` | upstream item → downstream item | Process and utility flow. Put inline valves, orifice plates and strainers in the chain in flow order. Add `line` and `medium` (`feedstock oil`, `combustion air`, `natural gas`, `quench water`, `smoke`, `tail gas`, `LP steam`, `condensate`, `carbon black (fluffy)`, `pellets`...). |
| `MEASURES` | instrument → item it senses | Where a transmitter, gauge or switch reads. Add `at` (`oil outlet`, `across strainer`, `reactor outlet after quench`, `filter inlet`). |
| `SIGNAL` | instrument → instrument or valve | Dashed signal lines: transmitter → controller, controller → valve, controller → controller (cascade). |
| `TRIPS` | interlock → valve or drive | Usually written through `interlocks` instead. |

Optional on any edge: `confidence`, `note`.

## lines

`{"id": "4\"-FO-101", "service": "feedstock oil", "size": "4\"", "spec": "A1", "insulation": "steam traced", "from": "T-101", "to": "P-101A/B suction"}`

## loops

Write the loops that the drawing shows clearly. `build_graph.py` also infers loops from shared
loop numbers (TT-103, TIC-103, TV-103) and from signal edges.

`{"id": "L-101", "controller": "FFIC-101", "measurements": ["FT-101", "FT-201"], "final_elements": ["FV-101"], "purpose": "oil-to-air ratio"}`

## interlocks

`{"tag": "I-101", "system": "BMS", "acts_on": ["XV-101"], "causes": ["flame failure", "low combustion air flow"]}`

Only list causes that are written on the drawing. If they are not shown, leave `causes` empty and
add an `uncertain` entry pointing at the cause-and-effect chart.

## uncertain

Anything you could not read or had to assume:
`{"item": "FT-201 → FFIC-101", "issue": "signal ends at text 'FROM FT-201', taken from note 2", "tile": "r1c2"}`

Never guess silently. An honest `uncertain` entry is worth more than a confident wrong edge.
