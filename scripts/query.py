#!/usr/bin/env python3
"""Ask questions of a built P&ID knowledge graph.

Usage:
    python query.py output/graph.json node FV-101        # everything about one tag
    python query.py output/graph.json upstream R-101     # what feeds it (process flow)
    python query.py output/graph.json downstream T-101   # where it goes
    python query.py output/graph.json path T-101 R-101   # process route between two tags
    python query.py output/graph.json loop FV-101        # control loops a tag belongs to
    python query.py output/graph.json trips XV-101       # what can trip a valve
    python query.py output/graph.json around E-101       # instruments and valves on or near an item
    python query.py output/graph.sqlite sql "select id, type from nodes where kind='equipment'"
"""
import json, sqlite3, sys
from collections import defaultdict, deque


def load(path):
    g = json.load(open(path))
    nodes = {n["id"]: n for n in g["nodes"]}
    out, inc = defaultdict(list), defaultdict(list)
    for e in g["edges"]:
        out[e["from"]].append(e)
        inc[e["to"]].append(e)
    return g, nodes, out, inc


def norm(t):
    import re
    s = t.strip().upper()
    m = re.match(r"^([A-Z]{1,5})\s*-?\s*(\d{2,5}[A-Z]?)$", s)
    return f"{m.group(1)}-{m.group(2)}" if m else s


def walk(start, nbrs, key):
    seen, order, q = {start}, [], deque([(start, 0)])
    while q:
        x, d = q.popleft()
        for e in nbrs[x]:
            if e["rel"] != "FLOWS_TO":
                continue
            y = e[key]
            if y not in seen:
                seen.add(y)
                order.append((d + 1, y, e))
                q.append((y, d + 1))
    return order


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path, cmd, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    if cmd == "sql":
        db = sqlite3.connect(path if path.endswith(".sqlite") else path.replace(".json", ".sqlite"))
        cur = db.execute(args[0])
        print(" | ".join(d[0] for d in cur.description))
        for row in cur:
            print(" | ".join("" if v is None else str(v) for v in row))
        return
    g, nodes, out, inc = load(path)
    tag = norm(args[0]) if args else ""
    if tag and tag not in nodes:
        close = [n for n in nodes if tag in n]
        sys.exit(f"{tag} not found." + (f" Did you mean: {', '.join(close[:8])}?" if close else ""))
    if cmd == "node":
        n = dict(nodes[tag]); n.pop("sources", None)
        print(json.dumps(n, indent=2))
        for e in out[tag]:
            print(f"  → {e['rel']} {e['to']}" + (f" [{e.get('line')}]" if e.get("line") else ""))
        for e in inc[tag]:
            print(f"  ← {e['rel']} {e['from']}" + (f" [{e.get('line')}]" if e.get("line") else ""))
    elif cmd in ("upstream", "downstream"):
        res = walk(tag, inc if cmd == "upstream" else out, "from" if cmd == "upstream" else "to")
        for d, y, e in res:
            n = nodes.get(y, {})
            print(f"{'  ' * (d - 1)}{y}  ({n.get('type') or n.get('kind', '')})" + (f"  via {e.get('line')}" if e.get("line") else ""))
    elif cmd == "path":
        dst = norm(args[1])
        prev, q = {tag: None}, deque([tag])
        while q:
            x = q.popleft()
            if x == dst:
                break
            for e in out[x]:
                if e["rel"] == "FLOWS_TO" and e["to"] not in prev:
                    prev[e["to"]] = x
                    q.append(e["to"])
        if dst not in prev:
            sys.exit(f"No process route from {tag} to {dst} on these drawings.")
        p, x = [], dst
        while x:
            p.append(x)
            x = prev[x]
        print(" → ".join(reversed(p)))
    elif cmd == "loop":
        hits = [l for l in g["loops"] if tag in [l["controller"], *l["measurements"], *l["final_elements"]]]
        for l in hits:
            print(f"{l['controller']}: reads {', '.join(l['measurements']) or '?'} → moves {', '.join(l['final_elements']) or '?'}" + (f"  ({l['purpose']})" if l.get("purpose") else ""))
        if not hits:
            print(f"{tag} is not part of any control loop found on the drawings.")
    elif cmd == "trips":
        hits = [i for i in g.get("interlocks", []) if tag in i.get("acts_on", [])]
        for i in hits:
            print(f"{i['tag']} ({i.get('system', '')}): {', '.join(i.get('causes', [])) or 'causes not on drawing'}")
        if not hits:
            print(f"No trip found for {tag}.")
    elif cmd == "around":
        for e in inc[tag] + out[tag]:
            other = e["from"] if e["to"] == tag else e["to"]
            n = nodes.get(other, {})
            print(f"{e['rel']:<9} {other:<12} {n.get('isa') or n.get('type') or n.get('kind', '')}" + (f"  at {e['at']}" if e.get("at") else ""))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
