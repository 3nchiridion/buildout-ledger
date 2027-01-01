#!/usr/bin/env python3
"""Writes stack/door.json: the little that the home page draws of the AI stack, so it never reads the page's 90 KB.
One slab per control point, top of the stack first: [id, layer, how many can supply it, 1 where a permission decides].
Run it whenever stack/stack.json changes. Usage: python3 stack/door.py"""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "stack.json")))
ORDER = ["applications", "models", "infrastructure", "chips", "energy", "physical"]
slabs = [[p["id"], p["layer"], p["count"]["n"], int(p["kind"] == "permission")] for l in ORDER for p in S["points"] if p["layer"] == l]
with open(os.path.join(HERE, "door.json"), "w") as f:
    json.dump({"as_of": S["as_of"], "points": len(S["points"]), "slabs": slabs}, f, separators=(",", ":")); f.write("\n")
