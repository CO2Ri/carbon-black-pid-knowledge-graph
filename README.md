# Carbon black P&ID → knowledge graph

A Claude Skill that reads carbon black plant P&IDs and turns them into a knowledge graph an AI
troubleshooting assistant can use: how equipment is connected, where every instrument measures,
how each control loop works, and which interlocks trip which valves.

Upload P&IDs as PDFs (exported from drawing software or scanned from paper) and you get:

1. **A plain-language plant summary** to give an LLM as context (`summary.md`)
2. **The full graph** in JSON and a queryable SQLite database
3. **A QA report** of uncertain connections and missing items, with carbon black design checks
4. **An interactive graph viewer** (`graph.html`)

![Example P&ID](docs/drawing.png)

![Graph viewer](docs/graph.png)

## Why

AI can't troubleshoot a plant it doesn't understand. Most of that understanding lives in the
P&IDs: that the feedstock oil passes a strainer, two pumps and a preheater before FV-101; that
FFIC-101 keeps it in ratio with combustion air; that XV-101 closes on a BMS trip; that TIC-301
holds the reactor outlet temperature with quench water. This skill turns those drawings into
structured context.

## What makes it carbon black specific

- A checklist of units, tags and loops found in furnace black plants (feedstock system, reactor
  zones, quench, air and oil preheaters, bag filter, tail gas, pelletiser, dryer) in
  `references/carbon_black_plant.md`
- Automatic design checks on the built graph:
  - feedstock, air, fuel and quench inlets on every reactor
  - a tripped shutdown valve upstream of the reactor feeds
  - oil-to-air ratio control (sets the grade)
  - a quench temperature loop on the reactor outlet
  - check valves on parallel pumps, a strainer before the feedstock pump
  - dP on the bag filter, temperature on the dryer

## How it works

```
drawings (PDF/PNG)
   │  scripts/prepare.py   render, clean up scans (deskew, lighting, contrast), cut overlapping tiles,
   │                       pull tag text from digital PDFs
   ▼
tiles + overview
   │  Claude reads each sheet tile by tile and writes one JSON extraction per sheet
   │  (references/extraction_schema.md), with confidence and "uncertain" notes
   ▼
extraction/*.json
   │  scripts/build_graph.py   merge sheets, infer loops, run QA and carbon black checks
   ▼
summary.md · graph.json · graph.sqlite · qa_report.md · graph.html
   │  scripts/query.py     upstream, downstream, path, loop, trips, around, SQL
```

## Install

**Claude (web or desktop):** download this repository as a ZIP and upload it as a skill in
Settings → Capabilities → Skills (availability depends on your plan and organisation settings).

**Claude Code:** clone into your skills folder:

```bash
git clone https://github.com/CO2Ri/carbon-black-pid-knowledge-graph ~/.claude/skills/carbon-black-pid-knowledge-graph
pip install -r ~/.claude/skills/carbon-black-pid-knowledge-graph/requirements.txt
```

Then ask: *"Build a knowledge graph from these P&IDs"* and attach your drawings.

## Try it on the example

`examples/` holds an illustrative reactor feed P&ID (`CB-PID-101.pdf`), a simulated scan of the
same drawing (`CB-PID-101-scanned.pdf`), the extraction file a careful read produces, and the
outputs. To rebuild them yourself:

```bash
python scripts/prepare.py examples/CB-PID-101.pdf --out work/
python scripts/build_graph.py examples/extraction/*.json --out output/ --work work/
python scripts/query.py output/graph.json path T-101 R-101
# T-101 → MV-FO101-1 → S-101 → P-101A → CHK-P101A → E-101 → FE-101 → FV-101 → XV-101 → R-101
python scripts/query.py output/graph.json loop FV-101
# FFIC-101: reads FT-101, FT-201 → moves FV-101  (keep feedstock oil in ratio with combustion air)
```

## Limits

- P&IDs show design intent. The running plant (DCS configuration, loops in manual, bypasses,
  MOCs) can differ, and the graph only knows what is drawn.
- Accuracy depends on drawing quality. Poor scans need a finer tile grid and more review.
- The graph needs engineering review before it informs any operating decision.
- The example drawing is illustrative, made for training. It is not a real plant.

## Author

Built by **Faiz M.**, Chemical Engineer and Carbon Black Production Specialist, with Claude.
More tools: [ProductionGPT](https://co2ri.github.io/Portfolio/guide.html) ·
[Carbon Black Plants map](https://co2ri.github.io/Portfolio/plants.html) ·
[LinkedIn](https://www.linkedin.com/in/faiz123zaif/)

MIT licence. Feedback and pull requests welcome: tell me what you'd want the graph to capture next.
