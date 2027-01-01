#!/usr/bin/env python3
"""Lists the companies and dollar tokens in home/figures.json that have no row in home/places.json. The home page leaves those off its earth.
Usage: python3 home/places.py   Standard library only."""
import json, os

H = os.path.dirname(os.path.abspath(__file__))
F, P = (json.load(open(os.path.join(H, n), encoding="utf-8")) for n in ("figures.json", "places.json"))
gone = [c[0] for c in F["ai"]["circles"] if c[0] not in P["companies"] and c[0] not in P["no_office"]] + [t[0] for t in F["tokenization"]["tokens"] if t[0] not in P["issuers"]]
print("No place for: " + ", ".join(gone) if gone else "Every company and token has a place.")
