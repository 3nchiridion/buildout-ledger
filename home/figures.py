#!/usr/bin/env python3
"""Writes home/figures.json: the few numbers and the two pictures the home page draws, so it never has to read the
two full ledgers (about 1.5 MB). Reads ai/ledger.json and tokenization/ledger.json and changes neither.

Usage: python3 home/figures.py [--check]
  --check  writes nothing; fails if home/figures.json is out of date with the ledgers.
Standard library only. Same ledgers in, same file out."""
import json, math, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "home", "figures.json")
DOT = 1e8                                   # one dot on the tokenization map: $100 million
FLOOR = 0.17                                # smallest circle, as a share of the largest, so that every player can be seen


def load(p):
    with open(os.path.join(ROOT, p)) as f:
        return json.load(f)


# ---------- AI: the map's headline, and a circle for every player, its area the money it touches ----------
def ai(L):
    """Headline: equity and purchase commitments that filings or the companies state. Press-only rows are left out.
    Circles: every money row, press reports included, as on the map, where each one is labelled."""
    amt = lambda f: f.get("amount_usd") or 0
    total = sum(amt(f) for f in L["flows"] if f["type"] in ("equity", "purchase_commitment") and f["grade"] != "reported")
    touch = {}
    for f in L["flows"]:
        if f["type"] not in ("product", "uses", "owns"):
            for i in (f["payer"], f["payee"]):
                touch[i] = touch.get(i, 0) + amt(f)
    # products sit inside their maker on the map's first view, so they have no circle of their own here either
    who = [e for e in L["entities"] if e["kind"] != "product"]
    top = max(touch.get(e["id"], 0) for e in who if e["kind"] != "sink")
    items = [{"id": e["id"], "name": e["name"], "b": "sink" if e["kind"] == "sink" else e.get("layer") or "capital",
              "k": {"investor": 1, "government": 1, "instrument": 2}.get(e["kind"], 0),
              "r": max(FLOOR, math.sqrt(touch.get(e["id"], 0) / top))} for e in who]
    return total, pack(items)


SIDE = {"capital": -1, "applications": -0.75, "models": -0.3, "infrastructure": 0.15, "sink": 0.35, "chips": 0.7, "energy": 1}
LEAN = 2.0


def pack(items, gap=0.05):
    """Largest first, each circle takes the free spot nearest the centre, touching two that are already there. The
    spot leans left to right from capital to energy, as on the map. Returns them inside a disc of radius 1."""
    items.sort(key=lambda a: (-a["r"], a["id"]))
    done = []
    for a in items:
        r, tx = a["r"] + gap / 2, SIDE[a["b"]] * LEAN
        if len(done) < 2:
            spots = [(0, 0.0, 0.0)] if not done else [(0, done[0][2] + r, 0.0)]
        else:
            spots = []
            for i, (x1, y1, r1) in enumerate(done):
                for x2, y2, r2 in done[i + 1:]:
                    dx, dy = x2 - x1, y2 - y1
                    d, p, q = math.hypot(dx, dy), r1 + r, r2 + r
                    if d >= p + q or d == 0:
                        continue
                    u = (p * p - q * q + d * d) / (2 * d)
                    h = math.sqrt(max(0.0, p * p - u * u))
                    for s in (h, -h):
                        x, y = x1 + (u * dx - s * dy) / d, y1 + (u * dy + s * dx) / d
                        spots.append((round(math.hypot(x, y) + r * 0.6 + abs(x - tx) * 0.12, 6), x, y))
            spots.sort()
        for _, x, y in spots:
            if all((x - X) ** 2 + (y - Y) ** 2 >= (r + R) ** 2 - 1e-7 for X, Y, R in done):
                break
        done.append((x, y, r)); a["x"], a["y"] = x, y
    cx, cy, R = enclose(items)
    return [[a["id"], a["name"], a["b"], a["k"], round((a["x"] - cx) / R, 4), round((a["y"] - cy) / R, 4), round(a["r"] / R, 4)] for a in items]


def enclose(items):
    """The smallest disc around all the circles, by walking toward whichever sticks out most."""
    cx = cy = 0.0
    for k in range(1, 4000):
        a = max(items, key=lambda a: math.hypot(a["x"] - cx, a["y"] - cy) + a["r"])
        cx += (a["x"] - cx) / (k + 8); cy += (a["y"] - cy) / (k + 8)
    return cx, cy, max(math.hypot(a["x"] - cx, a["y"] - cy) + a["r"] for a in items)


# ---------- Tokenization: the counted dollar tokens, as the map's own headline counts them, one dot per $100 million ----------
def tok(L):
    H = L["headline"]
    T = sorted(((i, x["amount"]) for i, x in H["by_instrument"].items() if x["class"] == "money" and x["counted"]), key=lambda t: (-t[1], t[0]))
    assert abs(sum(v for _, v in T) - H["money"]) < 1, "the dollar tokens do not add up to the headline"
    names = {e["id"]: e["name"] for e in L["entities"]}
    return H["money"], [[i, names[i], max(1, round(v / DOT))] for i, v in T]


def build():
    A, T = load("ai/ledger.json"), load("tokenization/ledger.json")
    (a, circles), (m, tokens) = ai(A), tok(T)
    return {"ai": {"as_of": A["as_of"], "deals_usd": round(a), "circles": circles},
            "tokenization": {"as_of": T["as_of"], "dollars_usd": round(m), "dot_usd": int(DOT), "tokens": tokens}}


def text(D):                                # a line per circle and per token, so a change reads as a change
    row = lambda r: "   " + json.dumps(r, ensure_ascii=False, separators=(",", ":"))
    a, t = D["ai"], D["tokenization"]
    return ('{\n "ai": {"as_of": "%s", "deals_usd": %d, "circles": [\n%s\n ]},\n "tokenization": {"as_of": "%s", "dollars_usd": %d, "dot_usd": %d, "tokens": [\n%s\n ]}\n}\n'
            % (a["as_of"], a["deals_usd"], ",\n".join(map(row, a["circles"])), t["as_of"], t["dollars_usd"], t["dot_usd"], ",\n".join(map(row, t["tokens"]))))


if __name__ == "__main__":
    new = text(build())
    json.loads(new)
    if "--check" in sys.argv:
        ok = os.path.exists(OUT) and open(OUT).read() == new
        print("home/figures.json is up to date" if ok else "home/figures.json is out of date: run python3 home/figures.py")
        sys.exit(0 if ok else 1)
    with open(OUT, "w") as f:
        f.write(new)
    D = json.loads(new)
    print(f"AI ${D['ai']['deals_usd']/1e12:.3f}T, {len(D['ai']['circles'])} circles; tokenized dollars ${D['tokenization']['dollars_usd']/1e9:.1f}B, {sum(t[2] for t in D['tokenization']['tokens'])} dots; {len(new)} bytes")
