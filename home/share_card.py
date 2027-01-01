#!/usr/bin/env python3
"""Draws og-home.png, the 1200x630 picture shown when buildoutledger.com is shared: the home page's own two pictures.
It carries no figures, so it does not go out of date between nights.

Usage: python3 home/share_card.py FONT_TTF OUT_PNG
  FONT_TTF: Hanken Grotesk Bold. Needs Pillow."""
import json, math, os, sys
from PIL import Image, ImageDraw, ImageFont

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures.json")))
FONT, OUT, S, W, H = sys.argv[1], sys.argv[2], 4, 1200, 630
INK, PAPER, MUTED = "#16171B", "#F6F5F1", "#62676F"
TINT = {"applications": "#F9DCE6", "models": "#D9E5FB", "infrastructure": "#D3EDDE", "chips": "#FBE2C2", "energy": "#F4EAB4", "capital": "#E5E2DA", "sink": INK}
im = Image.new("RGB", (W * S, H * S), PAPER)
d = ImageDraw.Draw(im)
font = lambda px: ImageFont.truetype(FONT, round(px * S))


def disc(x, y, r, **k):
    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], **k)


def text(x, y, t, px, fill=INK, anchor="mm"):
    d.text((x * S, y * S), t, font=font(px), fill=fill, anchor=anchor)


R, cy = 212, 352
text(W / 2, 74, "Follow the money into AI and onto blockchains", 47)
cx = 322
for _, name, band, kind, x, y, r in D["ai"]["circles"]:
    X, Y, q = cx + x * R, cy + y * R, r * R
    disc(X, Y, q, fill="#ffffff" if kind == 2 else TINT[band], outline=INK, width=round(1.2 * S))
    if kind == 1:
        disc(X, Y, q - 3, outline=INK, width=round(0.8 * S))
    if q > 26:
        words = name.split(" ")
        lines = [name] if len(words) < 3 else [words[0], " ".join(words[1:-1]), words[-1]]
        px = min(q * 0.3, *[(q - 4) / (font(100).getlength(t) / S / 200 + 0.12) for t in lines])
        for i, t in enumerate(lines):
            if px > 9:
                text(X, Y + (i - (len(lines) - 1) / 2) * px * 1.1, t, px, "#ffffff" if band == "sink" else INK)
cx = W - 322
n = sum(t[2] for t in D["tokenization"]["tokens"]); i = 0
for tid, _, k in D["tokenization"]["tokens"]:
    for _ in range(k):
        r, a = math.sqrt((i + 0.5) / n) * 0.985 * R, i * 2.399963229728653 - math.pi / 2; i += 1
        disc(cx + r * math.cos(a), cy + r * math.sin(a), 0.8 / math.sqrt(n) * R, fill={"usdt": "#12865A", "usdc": "#1F5BD6"}.get(tid, "#CC4E12"))
text(W / 2, H - 30, "buildoutledger.com", 22, MUTED)
im.resize((W, H), Image.LANCZOS).quantize(256, dither=Image.Dither.NONE).save(OUT, optimize=True)
print(OUT, os.path.getsize(OUT), "bytes")
