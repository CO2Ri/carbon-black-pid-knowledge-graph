#!/usr/bin/env python3
"""Merge P&ID extractions into one knowledge graph, check it, and write the outputs.

Usage:
    python build_graph.py extraction/*.json --out output/ [--work work/]

Inputs are the per-page extraction files written while reading the drawings
(format: references/extraction_schema.md). --work points at the folder made by
prepare.py so tags found in the PDF text layer can be cross-checked.

Outputs (in --out):
    graph.json      nodes, edges, lines, loops, interlocks and QA findings
    graph.sqlite    the same as tables (nodes, edges, lines, loops, findings)
    summary.md      plain-language plant summary to give an LLM as context
    qa_report.md    what needs an engineer's review, most important first
    graph.html      interactive view of the graph (open in a browser)
"""
import argparse, glob, json, re, sqlite3, sys
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------- tags
ISA_FIRST = {
    "A": "analysis", "B": "burner/flame", "C": "conductivity", "D": "density", "E": "voltage",
    "F": "flow", "G": "gauging/position", "H": "hand", "I": "current", "J": "power", "K": "time",
    "L": "level", "M": "moisture", "N": "user choice", "O": "user choice", "P": "pressure",
    "Q": "quantity", "R": "radiation", "S": "speed", "T": "temperature", "U": "multivariable",
    "V": "vibration", "W": "weight", "X": "on/off (unclassified)", "Y": "event/state", "Z": "position",
}
ISA_FUNC = {
    "A": "alarm", "C": "controller", "E": "element", "G": "glass/gauge", "I": "indicator",
    "K": "control station", "L": "light", "O": "orifice", "Q": "totaliser", "R": "recorder",
    "S": "switch", "T": "transmitter", "V": "valve", "Y": "relay/compute", "Z": "actuator",
}
EQUIP_PREFIX = {
    "T": "tank", "TK": "tank", "V": "vessel", "D": "drum", "P": "pump", "E": "heat exchanger",
    "H": "heater", "R": "reactor", "S": "strainer", "F": "filter", "BF": "bag filter",
    "C": "compressor", "K": "blower/compressor", "B": "blower", "DR": "dryer", "PL": "pelletiser",
    "SI": "silo", "HP": "hopper", "CV": "conveyor", "M": "mixer/motor", "X": "misc",
}
TAG_SPLIT = re.compile(r"^([A-Z]+)-?(\d+[A-Z]?)(.*)$")


def norm_tag(t: str) -> str:
    """'ft 101' / 'FT101' / 'FT - 101' -> 'FT-101'. Leaves free-form ids alone."""
    if t is None:
        return ""
    s = re.sub(r"\s+", " ", str(t).strip().upper().replace("–", "-").replace("—", "-"))
    m = re.match(r"^([A-Z]{1,5})\s*-?\s*(\d{2,5}[A-Z]?)$", s)
    return f"{m.group(1)}-{m.group(2)}" if m else s


def split_tag(tag: str):
    m = TAG_SPLIT.match(tag)
    return (m.group(1), m.group(2)) if m else (None, None)


def isa_describe(letters: str) -> str:
    if not letters:
        return ""
    first = letters[0]
    rest = letters[1:]
    mod = ""
    if rest[:1] == "D" and first in "PT":  # differential
        mod, rest = "differential ", rest[1:]
    if rest[:1] == "F" and first == "F":    # ratio (FF)
        mod, rest = "ratio ", rest[1:]
    funcs = [ISA_FUNC.get(c, c) for c in rest]
    return f"{mod}{ISA_FIRST.get(first, first)} " + " ".join(funcs)


def loop_role(letters: str) -> str | None:
    if not letters or letters[0] in "XH":
        return None
    if letters.endswith("V") or letters.endswith("CV"):
        return "final"
    if "C" in letters[1:]:
        return "controller"
    if letters.endswith("T") or letters.endswith("E"):
        return "measurement"
    if letters.endswith("I") or letters.endswith("G"):
        return "indicator"
    return None


# ---------------------------------------------------------------- merge
def load(files):
    nodes, edges, lines, loops, inter, unc, drawings = {}, [], {}, [], [], [], []
    for f in files:
        data = json.loads(Path(f).read_text())
        src = data.get("drawing", {}).get("number") or Path(f).stem
        drawings.append(data.get("drawing", {"number": src}))
        for n in data.get("nodes", []):
            tag = norm_tag(n.get("tag") or n.get("id"))
            if not tag:
                continue
            cur = nodes.setdefault(tag, {"id": tag, "sources": []})
            for k, v in n.items():
                if k in ("tag", "id") or v in (None, "", [], {}):
                    continue
                if k == "confidence":
                    cur[k] = max(cur.get(k, 0), float(v))
                elif k == "attrs":
                    cur.setdefault("attrs", {}).update(v)
                elif k not in cur:
                    cur[k] = v
            cur["sources"].append(src + (f" {n['where']}" if n.get("where") else ""))
        for e in data.get("edges", []):
            e = dict(e)
            e["from"], e["to"] = norm_tag(e.get("from")), norm_tag(e.get("to"))
            e["rel"] = (e.get("rel") or "FLOWS_TO").upper()
            e["source"] = src
            edges.append(e)
        for l in data.get("lines", []):
            lines.setdefault(l["id"], {}).update(l)
        for lp in data.get("loops", []):
            lp = dict(lp)
            lp["controller"] = norm_tag(lp.get("controller"))
            lp["measurements"] = [norm_tag(x) for x in lp.get("measurements", [])]
            lp["final_elements"] = [norm_tag(x) for x in lp.get("final_elements", [])]
            lp["declared"] = True
            loops.append(lp)
        for it in data.get("interlocks", []):
            it = dict(it)
            it["tag"] = norm_tag(it.get("tag"))
            it["acts_on"] = [norm_tag(x) for x in it.get("acts_on", [])]
            inter.append(it)
        for u in data.get("uncertain", []):
            unc.append(dict(u, source=src))
    # dedupe edges
    seen, uniq = set(), []
    for e in edges:
        k = (e["from"], e["to"], e["rel"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(e)
    return nodes, uniq, lines, loops, inter, unc, drawings


def enrich(nodes):
    for n in nodes.values():
        letters, num = split_tag(n["id"])
        kind = n.get("kind")
        if not kind and letters:
            kind = "equipment" if (letters in EQUIP_PREFIX and not loop_role(letters)) else "instrument"
            n["kind"] = kind
        if n.get("kind") in ("instrument", "valve") and letters:
            n.setdefault("isa", isa_describe(letters))
        if n.get("kind") == "equipment" and letters and "type" not in n:
            n["type"] = EQUIP_PREFIX.get(letters, "equipment")
        n.setdefault("confidence", 0.8)


def infer_loops(nodes, edges, loops):
    have = {lp["controller"] for lp in loops}
    by_num = defaultdict(list)
    for n in nodes.values():
        if n.get("kind") not in ("instrument", "valve"):
            continue
        letters, num = split_tag(n["id"])
        if letters and loop_role(letters):
            by_num[num].append((letters, n["id"]))
    sig_in, sig_out = defaultdict(set), defaultdict(set)
    for e in edges:
        if e["rel"] in ("SIGNAL", "CONTROLS"):
            sig_out[e["from"]].add(e["to"])
            sig_in[e["to"]].add(e["from"])
    for num, items in by_num.items():
        ctrls = [t for l, t in items if loop_role(l) == "controller"]
        for c in ctrls:
            if c in have:
                continue
            meas = sorted({t for l, t in items if loop_role(l) == "measurement"} | {x for x in sig_in[c] if loop_role(split_tag(x)[0] or "") == "measurement"})
            fin = sorted({t for l, t in items if loop_role(l) == "final"} | {x for x in sig_out[c] if (nodes.get(x, {}).get("kind") == "valve")})
            loops.append({"id": f"L-{num}", "controller": c, "measurements": meas, "final_elements": fin, "declared": False})
    # make sure declared loops also carry signal-edge members
    for lp in loops:
        c = lp["controller"]
        lp["measurements"] = sorted(set(lp["measurements"]) | {x for x in sig_in[c] if nodes.get(x, {}).get("kind") == "instrument"})
        lp["final_elements"] = sorted(set(lp["final_elements"]) | {x for x in sig_out[c] if nodes.get(x, {}).get("kind") == "valve"})
        lp.setdefault("id", f"L-{split_tag(c)[1]}")
    return loops


# ---------------------------------------------------------------- checks
SEV = {"high": 0, "medium": 1, "low": 2, "info": 3}


def text(n):
    return " ".join(str(v) for k, v in n.items() if k in ("type", "service", "medium", "attrs")).lower()


def check(nodes, edges, lines, loops, inter, unc, text_tags):
    F = []
    add = lambda sev, cat, item, msg: F.append({"severity": sev, "category": cat, "item": item, "issue": msg})
    ids = set(nodes)
    for e in edges:
        for end in ("from", "to"):
            if e[end] and e[end] not in ids:
                nodes[e[end]] = {"id": e[end], "kind": "unknown", "confidence": 0.3, "sources": [e["source"]], "placeholder": True}
                add("high", "Dangling connection", e[end], f"Referenced by a {e['rel']} edge ({e['from']} → {e['to']}) but never described. Check the tag on the drawing.")
    deg = defaultdict(int)
    for e in edges:
        deg[e["from"]] += 1
        deg[e["to"]] += 1
    measured = {e["from"] for e in edges if e["rel"] == "MEASURES"}
    tripped = {t for it in inter for t in it.get("acts_on", [])} | {e["to"] for e in edges if e["rel"] == "TRIPS"}
    controlled = {f for lp in loops for f in lp["final_elements"]}
    for n in nodes.values():
        k, conf = n.get("kind"), n.get("confidence", 0.8)
        if deg[n["id"]] == 0 and k not in ("note",):
            add("medium", "Orphan", n["id"], "Not connected to anything. Either a connection was missed or the item belongs to another sheet.")
        if conf < 0.7 and not n.get("placeholder"):
            add("low", "Low confidence", n["id"], f"Read with confidence {conf:.2f}. Confirm the tag and symbol on the drawing.")
        letters = split_tag(n["id"])[0] or ""
        if k == "instrument" and letters.endswith("T") and n["id"] not in measured:
            add("medium", "Measurement point", n["id"], "Transmitter has no MEASURES link, so where it reads is unknown.")
        if k == "valve":
            vt = str(n.get("type", "")).lower()
            if ("control" in vt or loop_role(letters) == "final") and n["id"] not in controlled:
                add("medium", "Control valve without controller", n["id"], "No controller signal found for this control valve.")
            if ("shutdown" in vt or letters.startswith(("XV", "SDV", "ESD"))) and n["id"] not in tripped:
                add("medium", "Shutdown valve without trip", n["id"], "No interlock or trip source found. Check the cause-and-effect chart.")
    for lp in loops:
        if not lp["final_elements"]:
            add("high" if lp.get("declared") else "medium", "Incomplete loop", lp["controller"], "Controller has no final element (valve, drive or setpoint target).")
        if not lp["measurements"]:
            add("medium", "Incomplete loop", lp["controller"], "Controller has no measurement input.")
    for u in unc:
        add("medium", "Flagged while reading", u.get("item", "?"), u.get("issue", "") + (f" ({u.get('tile')})" if u.get("tile") else ""))
    for t in sorted(set(text_tags) - set(nodes)):
        add("medium", "Tag on drawing not in graph", t, "Found in the PDF text layer but not extracted. It may be a missed symbol.")
    for n in nodes.values():
        if n.get("kind") == "connector":
            add("info", "Off-page connector", n["id"], f"{n.get('service', '')} — link this to the matching connector on the next sheet.".strip())
    F += carbon_black_checks(nodes, edges, loops, tripped)
    F.sort(key=lambda f: (SEV[f["severity"]], f["category"], f["item"]))
    return F


def upstream(edges, start, rel="FLOWS_TO"):
    inc = defaultdict(list)
    for e in edges:
        if e["rel"] == rel:
            inc[e["to"]].append(e["from"])
    seen, stack = set(), [start]
    while stack:
        x = stack.pop()
        for y in inc[x]:
            if y not in seen:
                seen.add(y)
                stack.append(y)
    return seen


def carbon_black_checks(nodes, edges, loops, tripped):
    F = []
    add = lambda sev, item, msg: F.append({"severity": sev, "category": "Carbon black check", "item": item, "issue": msg})
    reactors = [n for n in nodes.values() if "reactor" in str(n.get("type", "")).lower()]
    for r in reactors:
        ins = [e for e in edges if e["rel"] == "FLOWS_TO" and e["to"] == r["id"]]
        media = " ".join(str(e.get("medium", "")) + " " + str(e.get("line", "")) for e in ins).lower()
        for need, words in (("feedstock oil", ("oil", "feedstock", "fo-")), ("combustion air", ("air",)), ("fuel gas", ("gas", "fuel")), ("quench water", ("quench", "water"))):
            if not any(w in media for w in words):
                add("medium", r["id"], f"No {need} inlet found on the reactor. It may be on another sheet.")
        up = upstream(edges, r["id"])
        sdv = [u for u in up if nodes.get(u, {}).get("kind") == "valve" and u in tripped]
        if not sdv:
            add("high", r["id"], "No tripped shutdown valve found upstream of the reactor feeds. Confirm the burner management system interlocks.")
        else:
            add("info", r["id"], "Pass: tripped shutdown valves on reactor feeds: " + ", ".join(sorted(sdv)) + ".")
        ratio = [lp for lp in loops if (split_tag(lp["controller"])[0] or "").startswith("FF") or "ratio" in str(lp.get("purpose", "")).lower()]
        if not ratio:
            add("medium", r["id"], "No oil-to-air ratio controller found. On most furnace reactors this sets the grade.")
        else:
            add("info", r["id"], "Pass: oil-to-air ratio control by " + ", ".join(lp["controller"] for lp in ratio) + ".")
        tloops = [lp for lp in loops if (split_tag(lp["controller"])[0] or "").startswith("T") and any(r["id"] in str(nodes.get(m, {}).get("measures", "")) or r["id"] in m_targets(edges, m) for m in lp["measurements"])]
        if not tloops:
            add("medium", r["id"], "No temperature loop measuring the reactor outlet / quench found.")
        else:
            add("info", r["id"], "Pass: quench temperature control by " + ", ".join(lp["controller"] for lp in tloops) + ".")
    pumps = [n for n in nodes.values() if str(n.get("type", "")).lower().startswith("pump")]
    groups = defaultdict(list)
    for p in pumps:
        groups[re.sub(r"[A-Z]$", "", p["id"])].append(p["id"])
    for base, ps in groups.items():
        if len(ps) > 1:
            for p in ps:
                outs = [e["to"] for e in edges if e["rel"] == "FLOWS_TO" and e["from"] == p]
                if not any("check" in str(nodes.get(o, {}).get("type", "")).lower() for o in outs):
                    add("medium", p, "Parallel pump without a check valve on its discharge: back-flow through the idle pump is possible.")
                else:
                    add("info", p, "Pass: check valve on the discharge of this parallel pump.")
    for p in pumps:
        if "oil" in text(p) or "feedstock" in text(p):
            up = upstream(edges, p["id"])
            if not any("strainer" in str(nodes.get(u, {}).get("type", "")).lower() or "filter" in str(nodes.get(u, {}).get("type", "")).lower() for u in up):
                add("low", p["id"], "No strainer found upstream of the feedstock pump.")
            else:
                add("info", p["id"], "Pass: strainer upstream of the feedstock pump.")
    for n in nodes.values():
        t = str(n.get("type", "")).lower()
        if "bag filter" in t:
            if not any(e["rel"] == "MEASURES" and e["to"] == n["id"] and (split_tag(e["from"])[0] or "").startswith("PD") for e in edges):
                add("medium", n["id"], "No differential pressure measurement on the bag filter.")
        if "dryer" in t:
            if not any(e["rel"] == "MEASURES" and e["to"] == n["id"] and (split_tag(e["from"])[0] or "").startswith("T") for e in edges):
                add("low", n["id"], "No temperature measurement on the dryer.")
    return F


def m_targets(edges, inst):
    return " ".join(e["to"] for e in edges if e["rel"] == "MEASURES" and e["from"] == inst)


# ---------------------------------------------------------------- summary
def process_paths(nodes, edges, limit=60):
    out = defaultdict(list)
    for e in edges:
        if e["rel"] == "FLOWS_TO":
            out[e["from"]].append(e)
    inc = {e["to"] for e in edges if e["rel"] == "FLOWS_TO"}
    starts = [n for n in out if n not in inc]
    paths = []

    inmed = defaultdict(set)
    for e in edges:
        if e["rel"] == "FLOWS_TO" and e.get("medium"):
            inmed[e["to"]].add(e["medium"])

    def walk(node, path, media, cur):
        if len(paths) >= limit:
            return
        nxt = [e for e in out.get(node, []) if e["to"] not in path]
        same = [e for e in nxt if cur and e.get("medium") == cur]
        if same:
            nxt = same
        elif cur:  # medium changes here: skip outlets that belong to another inlet stream
            others = inmed[node] - {cur}
            nxt = [e for e in nxt if e.get("medium") not in others]
        if not nxt:
            paths.append((path, media))
            return
        for e in nxt:
            walk(e["to"], path + [e["to"]], media or e.get("medium"), e.get("medium") or cur)
    for s in starts:
        walk(s, [s], None, None)
    # merge paths that differ at exactly one position (parallel pumps, A/B filters)
    merged = []
    paths = [([x for x in p if label(nodes, x)], m) for p, m in paths]
    for p, m in paths:
        if any(q[0] == p for q in merged):
            continue
        for q in merged:
            if len(q[0]) == len(p) and sum(a != b for a, b in zip(q[0], p)) == 1:
                q[0] = [a if a == b else (a if " or " in a and b in a else f"{a} or {b}") for a, b in zip(q[0], p)]
                break
        else:
            merged.append([p, m])
    return merged


def label(nodes, t):
    n = nodes.get(t, {})
    k = n.get("kind")
    if k in ("valve",) and not str(n.get("type", "")).lower().startswith(("control", "shutdown")):
        return None  # leave manual and check valves out of the headline path
    return t


def summary_md(nodes, edges, lines, loops, inter, findings, drawings):
    L = []
    W = L.append
    nums = ", ".join(sorted({d.get("number", "?") for d in drawings}))
    W(f"# Plant summary from P&IDs ({nums})\n")
    W("Generated by the carbon black P&ID knowledge graph skill. Every item comes from the drawings; "
      "anything uncertain is listed in qa_report.md. Drawings show design intent, which may differ from the running plant.\n")
    for d in drawings:
        if d.get("title"):
            W(f"- **{d.get('number', '')}** {d.get('title', '')}" + (f", rev {d['rev']}" if d.get("rev") else ""))
    W("")
    eq = [n for n in nodes.values() if n.get("kind") == "equipment"]
    W(f"## Equipment ({len(eq)})\n")
    for n in sorted(eq, key=lambda x: x["id"]):
        extra = "; ".join(f"{k}: {v}" for k, v in (n.get("attrs") or {}).items())
        W(f"- **{n['id']}** — {n.get('service') or n.get('type', '')}" + (f" ({extra})" if extra else ""))
    W("\n## Process routes\n")
    for p, medium in process_paths(nodes, edges):
        shown = p
        W(f"- {('**' + medium + '**: ') if medium else ''}" + " → ".join(shown))
    W("\n## Control loops\n")
    for lp in sorted(loops, key=lambda x: x["controller"]):
        c = nodes.get(lp["controller"], {})
        meas = [f"{m} ({describe_point(nodes, edges, m)})" for m in lp["measurements"]]
        fin = [f"{f} ({describe_valve(nodes, edges, f)})" for f in lp["final_elements"]]
        purpose = f" Purpose: {lp['purpose']}." if lp.get("purpose") else ""
        W(f"- **{lp['controller']}** ({c.get('isa', '')}{', ' + c['location'] if c.get('location') else ''}) reads "
          f"{' and '.join(meas) or 'no measurement found'} and moves {' and '.join(fin) or 'no final element found'}.{purpose}")
    if inter:
        W("\n## Interlocks and trips\n")
        for it in inter:
            causes = ", ".join(it.get("causes", [])) or "causes not shown on this drawing"
            W(f"- **{it['tag']}** ({it.get('system', 'interlock')}) closes {', '.join(it.get('acts_on', []))} on: {causes}.")
    inst = [n for n in nodes.values() if n.get("kind") == "instrument"]
    W(f"\n## Instruments by equipment\n")
    where = defaultdict(list)
    for e in edges:
        if e["rel"] == "MEASURES":
            where[e["to"]].append(f"{e['from']}" + (f" ({e['at']})" if e.get("at") else ""))
    for k in sorted(where):
        W(f"- **{k}**: " + ", ".join(sorted(where[k])))
    if lines:
        W("\n## Line list\n")
        for l in sorted(lines.values(), key=lambda x: x["id"]):
            W(f"- {l['id']}: " + ", ".join(f"{k} {v}" for k, v in l.items() if k != "id"))
    hi = [f for f in findings if f["severity"] in ("high", "medium")]
    W(f"\n## Open questions\n\n{len(hi)} items need an engineer's review. See qa_report.md.")
    return "\n".join(L) + "\n"


def describe_point(nodes, edges, inst):
    tgt = [e for e in edges if e["rel"] == "MEASURES" and e["from"] == inst]
    if not tgt:
        return nodes.get(inst, {}).get("isa", "")
    e = tgt[0]
    return f"{nodes.get(inst, {}).get('isa', '')} on {e['to']}" + (f" {e['at']}" if e.get("at") else "")


def describe_valve(nodes, edges, v):
    n = nodes.get(v, {})
    on = [e for e in edges if e["rel"] == "FLOWS_TO" and e["to"] == v]
    line = n.get("line") or (on[0].get("line") if on else "")
    return f"{n.get('type', 'final element')}" + (f" on {line}" if line else "")


def qa_md(findings):
    L = ["# QA report\n", "Review these before using the graph. Sorted by severity.\n"]
    counts = defaultdict(int)
    for f in findings:
        counts[f["severity"]] += 1
    L.append(" · ".join(f"{k}: {counts[k]}" for k in ("high", "medium", "low", "info")) + "\n")
    L.append("| Severity | Category | Item | Issue |\n|---|---|---|---|")
    for f in findings:
        L.append(f"| {f['severity']} | {f['category']} | {f['item']} | {f['issue'].replace('|', '/')} |")
    return "\n".join(L) + "\n"


def write_sqlite(path, nodes, edges, lines, loops, findings):
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    c = db.cursor()
    c.execute("create table nodes(id text primary key, kind text, type text, service text, isa text, confidence real, data text)")
    c.execute("create table edges(src text, dst text, rel text, line text, medium text, at text, confidence real, data text)")
    c.execute("create table lines(id text primary key, data text)")
    c.execute("create table loops(controller text, id text, measurements text, final_elements text, purpose text)")
    c.execute("create table findings(severity text, category text, item text, issue text)")
    for n in nodes.values():
        c.execute("insert into nodes values(?,?,?,?,?,?,?)", (n["id"], n.get("kind"), n.get("type"), n.get("service"), n.get("isa"), n.get("confidence"), json.dumps(n)))
    for e in edges:
        c.execute("insert into edges values(?,?,?,?,?,?,?,?)", (e["from"], e["to"], e["rel"], e.get("line"), e.get("medium"), e.get("at"), e.get("confidence"), json.dumps(e)))
    for l in lines.values():
        c.execute("insert into lines values(?,?)", (l["id"], json.dumps(l)))
    for lp in loops:
        c.execute("insert into loops values(?,?,?,?,?)", (lp["controller"], lp["id"], ",".join(lp["measurements"]), ",".join(lp["final_elements"]), lp.get("purpose")))
    for f in findings:
        c.execute("insert into findings values(?,?,?,?)", (f["severity"], f["category"], f["item"], f["issue"]))
    db.commit()
    db.close()


def write_html(path, graph):
    tpl = (Path(__file__).parent / "viewer_template.html").read_text()
    path.write_text(tpl.replace("/*GRAPH*/null", json.dumps(graph).replace("</", "<\\/")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="extraction JSON files")
    ap.add_argument("--out", default="output")
    ap.add_argument("--work", default=None, help="prepare.py output folder, for text-layer tag cross-check")
    a = ap.parse_args()
    files = [f for pat in a.inputs for f in glob.glob(pat)]
    if not files:
        sys.exit("no extraction files found")
    nodes, edges, lines, loops, inter, unc, drawings = load(files)
    enrich(nodes)
    for it in inter:
        nodes.setdefault(it["tag"], {"id": it["tag"], "kind": "interlock", "confidence": 0.8, "sources": []})
        for v in it.get("acts_on", []):
            if not any(e["rel"] == "TRIPS" and e["from"] == it["tag"] and e["to"] == v for e in edges):
                edges.append({"from": it["tag"], "to": v, "rel": "TRIPS", "source": "interlock list"})
    loops = infer_loops(nodes, edges, loops)
    text_tags = []
    if a.work:
        for tf in Path(a.work).glob("p*/text_tags.json"):
            text_tags += json.loads(tf.read_text()).get("tags", [])
        text_tags = [norm_tag(t) for t in text_tags]
    findings = check(nodes, edges, lines, loops, inter, unc, text_tags)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    graph = {"drawings": drawings, "nodes": list(nodes.values()), "edges": edges, "lines": list(lines.values()),
             "loops": loops, "interlocks": inter, "findings": findings}
    (out / "graph.json").write_text(json.dumps(graph, indent=2))
    write_sqlite(out / "graph.sqlite", nodes, edges, lines, loops, findings)
    (out / "summary.md").write_text(summary_md(nodes, edges, lines, loops, inter, findings, drawings))
    (out / "qa_report.md").write_text(qa_md(findings))
    write_html(out / "graph.html", graph)
    c = defaultdict(int)
    for f in findings:
        c[f["severity"]] += 1
    print(f"{len(nodes)} nodes, {len(edges)} edges, {len(loops)} loops, {len(inter)} interlocks")
    print("findings: " + ", ".join(f"{k} {c[k]}" for k in ("high", "medium", "low", "info")))
    print(f"wrote graph.json, graph.sqlite, summary.md, qa_report.md, graph.html to {out}/")


if __name__ == "__main__":
    main()
