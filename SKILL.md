---
name: carbon-black-pid-knowledge-graph
description: Turns carbon black plant P&IDs (digital or scanned PDFs or images) into a knowledge graph of equipment, lines, instruments, control loops and interlocks, with a plain-language plant summary for AI troubleshooting, a queryable database and a QA report of anything uncertain. Use when someone uploads P&IDs or asks to map, digitise or query how a carbon black (or similar process) plant is connected.
---

# Carbon black P&ID to knowledge graph

Read P&ID drawings sheet by sheet, record what is on them in a fixed JSON format, then let the
scripts merge, check and publish the graph. The model does the reading; the scripts do the
bookkeeping and the checks, so the result is consistent and reviewable.

## What you produce

In an `output/` folder:

1. `summary.md` — plain-language plant summary: equipment, process routes, control loops,
   interlocks, instruments by equipment. This is what an LLM troubleshooting assistant gets as context.
2. `graph.json` and `graph.sqlite` — the full graph, for code and SQL.
3. `qa_report.md` — what an engineer must review, most important first, including carbon black
   design checks (oil-to-air ratio control, BMS shutdown valves, quench temperature loop, check
   valves on parallel pumps, strainer before the feed pump, bag filter dP).
4. `graph.html` — interactive view of the graph.

## Workflow

1. **Set up.** `pip install pymupdf pillow numpy` if they are missing.
2. **Prepare the drawings.**
   `python scripts/prepare.py <drawings...> --out work/`
   This renders each page, cleans up scans (deskew, lighting, contrast), cuts overlapping tiles,
   and pulls tag-like text from digital PDFs for a later cross-check. It prints one line per page.
3. **Read each sheet.** Follow `references/reading_pids.md`: overview first, then every tile in
   order, following lines across tile edges. Use `references/carbon_black_plant.md` as the checklist
   of what a carbon black plant should contain and how to name things.
4. **Write one extraction file per sheet** to `extraction/<drawing number>.json` in the format of
   `references/extraction_schema.md`. Include confidence on every item and an `uncertain` entry for
   anything assumed. Do not invent tags, trip causes, set points or line numbers that are not on
   the drawing.
5. **Build and check.**
   `python scripts/build_graph.py extraction/*.json --out output/ --work work/`
6. **Fix what you can.** Read `output/qa_report.md`. Findings of the kind "tag on drawing not in
   graph", "dangling connection" and "measurement point" are usually reading misses: look at the
   tile again, correct the extraction file and rebuild. Leave genuine drawing gaps (causes not
   shown, items on another sheet) as findings for the engineer.
7. **Report back** with the counts printed by the build, the top review items, and the output
   files. Offer to answer questions using `scripts/query.py`.

## Answering questions afterwards

```
python scripts/query.py output/graph.json node FV-101
python scripts/query.py output/graph.json upstream R-101
python scripts/query.py output/graph.json path T-101 R-101
python scripts/query.py output/graph.json loop FV-101
python scripts/query.py output/graph.json trips XV-101
python scripts/query.py output/graph.json around E-101
python scripts/query.py output/graph.sqlite sql "select * from findings where severity='high'"
```

Base answers on the graph, say which drawing each fact came from, and remind the user that P&IDs
show design intent: the running plant (DCS configuration, bypasses, MOCs) can differ.

## Try it without your own drawings

`examples/` has an illustrative drawing (`CB-PID-101.pdf`), a simulated scan of it
(`CB-PID-101-scanned.pdf`), the extraction file a careful read produces, and the outputs.
Run steps 2–6 on either PDF and compare with `examples/output/`.

## Multi-sheet plants

Use one extraction file per sheet. Name off-page connectors with the same label on both sheets
(for example `SMOKE TO BAG FILTER`), or add a `FLOWS_TO` edge between the two connector ids, so the
merged graph is continuous. `build_graph.py` lists every connector as an info finding to help.

## Limits

- Accuracy depends on drawing quality. Poor scans need a finer `--grid` and more review.
- The graph reflects the drawings only. It needs engineering review before it is used for
  operating decisions.
