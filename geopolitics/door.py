#!/usr/bin/env python3
"""Writes geopolitics/door.json: the few numbers the home page needs to draw the geopolitics picture on its earth.
Run it whenever geopolitics.json or points.json changes.   python3 geopolitics/door.py [--check]"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
load = lambda n: json.load(open(os.path.join(HERE, n), encoding="utf-8"))
G, P = load("geopolitics.json"), load("points.json")
n, arcs = {}, {}
for p in P["points"]:
    for cc in {x["cc"] for x in p["places"] if x["role"] in ("holds", "makes", "part")}:
        n[cc] = n.get(cc, 0) + 1
for l in G["limits"]:
    if l["group"] == "supply" and not l["opens"]:
        for to in l["to"]:
            if l["from"] in n and to in n:
                arcs[(l["from"], to)] = arcs.get((l["from"], to), 0) + (l["status"] == "in force")
gov = [[cc, G["governments"][cc]["name"], G["governments"][cc]["lat"], G["governments"][cc]["lon"], k] for cc, k in sorted(n.items(), key=lambda a: (-a[1], a[0]))]
out = {"as_of": G["as_of"], "in_force": sum(l["status"] == "in force" and not l["opens"] for l in G["limits"]), "governments": gov, "arcs": [[a, b, k] for (a, b), k in sorted(arcs.items())]}
text = json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n"
path = os.path.join(HERE, "door.json")
if "--check" in sys.argv:
    sys.exit(0 if os.path.exists(path) and open(path, encoding="utf-8").read() == text else "geopolitics/door.json is out of date")
open(path, "w", encoding="utf-8").write(text)
