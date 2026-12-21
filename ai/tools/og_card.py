#!/usr/bin/env python3
"""Renders the 1200x630 share card for buildoutledger.com/ai (served as /og.png) from the built AI ledger.
The figures are the AI map's headline: equity and purchase commitments, split by status, with press-only rows shown
striped and never counted (the same sums the home page and the map draw). The tokenization card's sibling.

Usage: og_card.py LEDGER_JSON FONT_DIR OUT_PNG
  FONT_DIR: node_modules/@fontsource after `npm i @fontsource/hanken-grotesk @fontsource/jetbrains-mono`.
  Renders with Playwright for Python when it is installed (Chrome from $CHROME if set), otherwise with Node's
  `playwright` package. `--html OUT_HTML` writes the card's HTML instead of rendering it."""
import json, sys, os, datetime, subprocess, tempfile

INK = "#16171B"


def money(v):
    return f"${v/1e12:.2f}T" if v >= 1e12 else f"${v/1e9:.0f}B" if v >= 1e9 else f"${v/1e6:.0f}M"


def figures(L):
    base = [f for f in L["flows"] if f["type"] in ("equity", "purchase_commitment")]
    firm = [f for f in base if f["grade"] != "reported"]
    s = lambda fs: sum(f.get("amount_usd") or 0 for f in fs)
    moved = s([f for f in firm if f["status"] == "cash_moved"])
    signed = s([f for f in firm if f["status"] == "contracted"])
    announced = s([f for f in firm if f["status"] not in ("cash_moved", "contracted")])
    press = s([f for f in base if f["grade"] == "reported"])
    return moved, signed, announced, press


LAYERS = [("APPLICATIONS", "--t-applications", ["ChatGPT", "Claude", "Gemini", "Cursor"]),
          ("MODELS", "--t-models", ["OpenAI", "Anthropic", "Meta"]),
          ("INFRASTRUCTURE", "--t-infrastructure", ["Microsoft", "Oracle", "Amazon", "CoreWeave"]),
          ("CHIPS", "--t-chips", ["Nvidia", "TSMC", "Broadcom"]),
          ("ENERGY", "--t-energy", ["Constellation", "Bloom Energy"])]
CAPITAL = ["SoftBank", "Apollo", "Blue Owl"]


def html(L, FD):
    moved, signed, announced, press = figures(L)
    total = moved + signed + announced
    asof = L.get("as_of") or L.get("asof")
    d = datetime.date.fromisoformat(asof[:10]); asof_s = f"{d.day} {d.strftime('%b').upper()} {d.year}"
    segs = [(INK, moved, f"{money(moved)} moved"), ("#646872", signed, f"{money(signed)} signed"), ("#B9BDC5", announced, f"{money(announced)} announced")]
    width = total + press
    bar = "".join(f'<i style="flex:{v/width};background:{c}"></i>' for c, v, _ in segs) + f'<i class="press" style="flex:{press/width}"></i>'
    key = "".join(f'<span><b style="background:{c}"></b>{t}</span>' for c, _, t in segs)
    boxes = "".join(f'<div class="box"><div class="k">{k}</div><div class="chips">' + "".join(f'<span style="background:var({t})">{n}</span>' for n in ns) + "</div></div>"
                    for k, t, ns in LAYERS)
    boxes += '<div class="box cap"><div class="k">CAPITAL · FUNDS EVERY LAYER</div><div class="chips">' + "".join(f"<span>{n}</span>" for n in CAPITAL) + "</div></div>"
    ff = "".join(f"@font-face{{font-family:'{fam}';font-weight:{w};src:url('file://{FD}/{pkg}/files/{pkg}-latin-{w}-normal.woff2') format('woff2')}}"
                 for fam, pkg, ws in (("Hanken Grotesk", "hanken-grotesk", (400, 500, 600, 700)), ("JetBrains Mono", "jetbrains-mono", (400, 500, 600))) for w in ws)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{ff}
:root{{--paper:#F6F5F1;--ink:{INK};--ink-2:#3B3E46;--muted:#6C717D;--line-2:#C8C4BA;--warn:#A86A12;
--t-applications:#FBE7EE;--t-models:#E6EDFB;--t-infrastructure:#E2F2E9;--t-chips:#FCEEDC;--t-energy:#F7F0D3;--t-capital:#EDEBE6;
--sans:'Hanken Grotesk',sans-serif;--mono:'JetBrains Mono',monospace}}
*{{box-sizing:border-box}} body{{margin:0;width:1200px;height:630px;background:var(--paper);color:var(--ink);font-family:var(--sans);position:relative;overflow:hidden}}
.l{{position:absolute;left:64px;top:58px;width:560px}}
.kick{{font:500 15px var(--mono);letter-spacing:.08em;color:var(--muted)}}
h1{{font:700 63px/1.03 var(--sans);letter-spacing:-.02em;margin:19px 0 16px}}
.sub{{font:400 22px/1.36 var(--sans);color:var(--ink-2);margin:0 0 43px}}
.n{{display:flex;align-items:baseline;gap:14px}} .n b{{font:600 76px/0.9 var(--mono);letter-spacing:-.03em;white-space:nowrap}} .n span{{font:400 18px/1.36 var(--sans);color:var(--ink-2);max-width:240px;padding-bottom:0}}
.bar{{display:flex;height:13px;border-radius:2px;overflow:hidden;margin:21px 0 12px}} .bar i{{display:block}}
.press{{background:repeating-linear-gradient(135deg,var(--warn) 0 3px,#F3E6D2 3px 7px)}}
.key{{display:flex;flex-wrap:wrap;gap:7px 18px;font:400 15px var(--sans);color:var(--ink-2)}} .key b{{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:7px;vertical-align:-1px}}
.key .p b{{background:repeating-linear-gradient(135deg,var(--warn) 0 2px,#F3E6D2 2px 5px)}}
.r{{position:absolute;left:724px;top:52px;width:412px;display:flex;flex-direction:column;gap:9px}}
.box{{border:1.4px solid var(--ink);border-radius:10px;background:#fff;padding:7px 12px 7px}}
.box.cap{{border:1.4px dashed var(--line-2);background:transparent}}
.k{{font:600 11.5px var(--mono);letter-spacing:.06em;margin-bottom:9px}} .cap .k{{color:var(--muted);margin-bottom:12px}}
.chips{{display:flex;flex-wrap:wrap;gap:7px}} .chips span{{font:500 15px var(--sans);border:1.2px solid var(--ink);border-radius:7px;padding:5px 9.5px;white-space:nowrap}}
.cap .chips{{gap:9px;padding-left:2px}} .cap .chips span{{background:var(--t-capital);font-size:14px;padding:3px 9.5px;box-shadow:0 0 0 2px #fff,0 0 0 3px var(--ink)}}
.url{{position:absolute;right:64px;bottom:50px;font:500 17px var(--mono)}}
</style></head><body>
<div class="l"><div class="kick">AS OF {asof_s} · EVERY LINE IS A SOURCED ROW</div>
<h1>The AI Buildout<br>Ledger</h1>
<p class="sub">Who pays whom to build AI, from filings and company announcements.</p>
<div class="n"><b>{money(total)}</b><span>committed and invested, as filings and the companies state it</span></div>
<div class="bar">{bar}</div>
<div class="key">{key}<span class="p"><b></b>{money(press)} press only, not counted</span></div></div>
<div class="r">{boxes}</div><div class="url">buildoutledger.com</div></body></html>"""


def render(page_html, out):
    out = os.path.abspath(out)
    tmp = os.path.join(os.path.dirname(out), "_og.html"); open(tmp, "w").write(page_html)
    try:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            js = ("const { chromium } = require('playwright');(async () => { const b = await chromium.launch({args:['--no-sandbox','--allow-file-access-from-files']});"
                  "const pg = await b.newPage({viewport:{width:1200,height:630}}); await pg.goto('file://' + process.argv[2]); await pg.waitForTimeout(800);"
                  "await pg.screenshot({path: process.argv[3]}); await b.close(); })();")
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(js)
            try:
                subprocess.run(["node", f.name, tmp, out], check=True)
            finally:
                os.remove(f.name)
            return
        with sync_playwright() as p:
            kw = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
            b = p.chromium.launch(args=["--no-sandbox", "--allow-file-access-from-files"], **kw)
            pg = b.new_page(viewport={"width": 1200, "height": 630})
            pg.goto("file://" + tmp); pg.wait_for_timeout(800); pg.screenshot(path=out); b.close()
    finally:
        os.remove(tmp)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--html"]
    L = json.load(open(args[0])); page = html(L, os.path.abspath(args[1]))
    if "--html" in sys.argv:
        open(args[2], "w").write(page); print("wrote", args[2])
    else:
        render(page, args[2]); print("wrote", args[2])
