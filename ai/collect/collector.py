#!/usr/bin/env python3
"""The AI Buildout Ledger's collector. Runs in GitHub Actions (open network, keyless), never in the ledger build, and
spends no model tokens. It finds what is new since its last run at primary sources for entities already on the map, keeps
each raw response with its URL and time, and writes a digest. It never writes ledger rows: the daily run reads the digest
and the snapshots from git and decides what becomes an event.

Reads:
  SEC EDGAR submissions   every entity with a CIK in ai/raw/declared.json, plus registry sec.sec_tickers
                          (new 8-K/6-K/10-Q/10-K/20-F/S-1 filings; the 8-K and 6-K press-release text is kept)
  SEC XBRL companyconcept every concept in declared.json "concepts" (facts not yet in ai/raw/xbrl_facts.csv), and the
                          registry's sec.xbrl_watch concepts (not on the map yet: kind xbrl_watch, for the weekly pass)
  rss                     a company's own newsroom feed (item text is kept)
  huggingface             new open-weight model repositories by lab (Hugging Face's public model API)
  federal_register        Federal Register documents by term and agency
  usaspending             federal awards to tracked recipients
  press                   press leads: news articles (GDELT's public DOC API) whose headline names an entity on the map
                          and a deal word; the article text is kept so a press-only (reported) row can cite it, and the
                          daily run looks for a filing or company release that confirms it

<run> is the UTC time of the run, YYYY-MM-DDTHHMMZ.
Usage: python3 collector.py REGISTRY.json DECLARED.json XBRL.csv STATE.json OUT_DIR [--lookback DAYS]
A read that has never run before (a new registry entry, or the first run of all) looks back to the registry's
backfill_since date instead, so adding a source also fills its history since the last published run.
Writes OUT_DIR/<run>/<kind>/<id>.json per item, OUT_DIR/<run>/digest.json (new items only),
OUT_DIR/<run>/summary.json (each read: ok, count, error) and updates STATE.json (what has been seen).
SEC asks automated clients to name a contact in the User-Agent: set SEC_USER_AGENT (repository variable) to
"Build Out Ledger <contact address>"; without it a generic agent is sent and SEC may refuse. Standard library only."""
import csv, datetime as dt, html.parser, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

UA = "buildoutledger-collector/1.0 (+https://buildoutledger.com/ai/)"
# One line only: a line break in the repo variable makes every SEC request fail before it is sent (16 Dec 2026).
SEC_UA = " ".join((os.environ.get("SEC_USER_AGENT") or "").split()) or UA
TIMEOUT = 40
_NOW = dt.datetime.now(dt.timezone.utc)
TODAY = _NOW.date()
STAMP = _NOW.strftime("%Y-%m-%dT%H%MZ")   # one folder per run, so two runs on one day never overwrite each other


def http(url, body=None, headers=None, tries=3, backoff=2, sec=False, timeout=TIMEOUT):
    h = {"User-Agent": SEC_UA if sec else UA, "Accept": "application/json, application/xml, text/xml, text/html;q=0.9, */*;q=0.5"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    last = None
    for k in range(tries):
        req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = {"status": r.status, "text": r.read().decode("utf-8", "replace")}
                if sec:
                    time.sleep(0.15)  # SEC fair access: well under 10 requests a second
                return out
        except urllib.error.HTTPError as e:
            last = {"status": e.code, "text": e.read().decode("utf-8", "replace")[:2000]}
            if e.code not in (429, 500, 502, 503, 504):
                return last
        except Exception as e:  # network error: retry
            last = {"status": None, "text": f"{type(e).__name__}: {e}"}
        time.sleep(backoff * (k + 1))
    return last


class _Text(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article"}

    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        elif tag in self.BLOCK: self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip: self.skip -= 1
        elif tag in self.BLOCK: self.out.append("\n")

    def handle_data(self, d):
        if not self.skip: self.out.append(d)


def to_text(markup, limit):
    p = _Text()
    try:
        p.feed(markup)
    except Exception:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup))[:limit]
    t = "".join(p.out).replace("\xa0", " ")
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n\n", t).strip()
    return t[:limit]


def since_date(lookback):
    return TODAY - dt.timedelta(days=lookback)


# ---------- reads ----------

def sec_targets(declared, reg, log):
    """(entity, cik10, sec_name) for every declared CIK plus the registry's tickers."""
    out = {e["id"]: (e["cik"].zfill(10), e["name"]) for e in declared["entities"] if e.get("cik")}
    tick = reg["sec"].get("sec_tickers") or {}
    if tick:
        r = http("https://www.sec.gov/files/company_tickers.json", sec=True)
        try:
            j = json.loads(r["text"]); by = {v["ticker"].upper(): v for v in j.values()}
            for ent, t in tick.items():
                v = by.get(t.upper())
                if not v: log.append(f"sec_tickers: {t} ({ent}) not in SEC's ticker file"); continue
                out.setdefault(ent, (str(v["cik_str"]).zfill(10), v["title"]))
        except Exception as e:
            log.append(f"sec_tickers: ticker file unreadable ({r and r.get('status')}): {e}")
    return [(ent, cik, name) for ent, (cik, name) in sorted(out.items())]


def sec_filings(ent, cik, sec_name, reg, since, seen, write, log):
    cfg = reg["sec"]; items = []
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    r = http(url, sec=True)
    if r["status"] != 200:
        raise RuntimeError(f"submissions {cik}: HTTP {r['status']}")
    rec = json.loads(r["text"])["filings"]["recent"]
    for i, accn in enumerate(rec["accessionNumber"]):
        form, filed = rec["form"][i], rec["filingDate"][i]
        if form not in cfg["forms"] or dt.date.fromisoformat(filed) < since:
            continue
        key = f"sec:{accn}"
        if key in seen:
            continue
        cikn = str(int(cik)); nodash = accn.replace("-", "")
        base = f"https://www.sec.gov/Archives/edgar/data/{cikn}/{nodash}/"
        primary = base + rec["primaryDocument"][i] if rec["primaryDocument"][i] else base
        it = {"id": key, "kind": "sec_filing", "entities": [ent], "grade": "filed", "form": form, "accn": accn,
              "filed": filed, "report_date": rec.get("reportDate", [""] * (i + 1))[i], "items_8k": rec.get("items", [""] * (i + 1))[i],
              "sec_name": sec_name, "description": rec.get("primaryDocDescription", [""] * (i + 1))[i],
              "url": primary, "index_url": base, "title": f"{sec_name} {form} filed {filed}"}
        docs = []
        if form in cfg["text_forms"]:
            idx = http(base + "index.json", sec=True)
            names = []
            try:
                names = [x["name"] for x in json.loads(idx["text"])["directory"]["item"]]
            except Exception:
                pass
            ex = [n for n in names if re.search(r"ex-?99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))]
            for n in (ex or [rec["primaryDocument"][i]])[: cfg["max_docs_per_filing"]]:
                d = http(base + n, sec=True)
                if d["status"] == 200:
                    docs.append({"url": base + n, "text": to_text(d["text"], cfg["max_chars_per_doc"])})
        it["snapshot"] = write("sec", f"{ent}-{nodash}", {"item": it, "fetched_at": now(), "request": url, "documents": docs})
        items.append(it); seen[key] = str(TODAY)
    return items


def sec_xbrl(declared, xbrl_csv, reg, seen, write, log):
    have = set()
    if os.path.exists(xbrl_csv):
        with open(xbrl_csv) as f:
            for r in csv.DictReader(f):
                have.add((r["entity"], r["concept"], r["accn"], r["start"], r["end"]))
    cik = {e["id"]: e["cik"].zfill(10) for e in declared["entities"] if e.get("cik")}
    window = TODAY - dt.timedelta(days=reg["sec"]["xbrl_window_days"])
    items, errs = [], []
    on_map = set(declared.get("concepts", {}))
    watch = {f"{ent}|{c}" for ent, cs in (reg["sec"].get("xbrl_watch") or {}).items() for c in cs} - on_map
    for key in sorted(on_map | watch):
        ent, concept = key.split("|", 1)
        if ent not in cik:
            continue
        url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik[ent]}/us-gaap/{concept}.json"
        r = http(url, sec=True)
        if r["status"] == 404 and key in watch:
            log.append(f"xbrl_watch: {ent} does not report {concept}"); continue
        if r["status"] != 200:
            errs.append(f"{key}: HTTP {r['status']}"); continue
        rows = []
        for unit, facts in json.loads(r["text"]).get("units", {}).items():
            if unit != "USD":
                continue
            for x in facts:
                if x.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A") or dt.date.fromisoformat(x["filed"]) < window:
                    continue
                t = (ent, concept, x["accn"], x.get("start", ""), x["end"])
                if t in have or f"xbrl:{'|'.join(t)}" in seen:
                    continue
                rows.append({"entity": ent, "concept": concept, "start": x.get("start", ""), "end": x["end"], "val": x["val"],
                             "accn": x["accn"], "form": x["form"], "filed": x["filed"]})
        if rows:
            kind = "xbrl_watch" if key in watch else "xbrl_facts"
            it = {"id": f"xbrl:{key}:{max(r['filed'] for r in rows)}", "kind": kind, "entities": [ent], "grade": "filed",
                  "concept": concept, "rows": len(rows), "url": url,
                  "title": f"{len(rows)} new XBRL fact(s): {ent} {concept}" + (" (concept not on the map: weekly pass)" if kind == "xbrl_watch" else "")}
            it["snapshot"] = write("xbrl", f"{ent}-{concept}", {"item": it, "fetched_at": now(), "request": url, "csv_rows": rows})
            items.append(it)
            for x in rows:
                seen[f"xbrl:{x['entity']}|{x['concept']}|{x['accn']}|{x['start']}|{x['end']}"] = str(TODAY)
    return items, errs


def _feed_items(text):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for i in root.iter("item"):
        out.append({"title": (i.findtext("title") or "").strip(), "link": (i.findtext("link") or "").strip(),
                    "guid": (i.findtext("guid") or i.findtext("link") or "").strip(), "date": (i.findtext("pubDate") or "").strip(),
                    "summary": i.findtext("description") or ""})
    for e in root.iter("{http://www.w3.org/2005/Atom}entry"):
        link = e.find("a:link", ns)
        out.append({"title": (e.findtext("a:title", "", ns) or "").strip(), "link": link.get("href") if link is not None else "",
                    "guid": e.findtext("a:id", "", ns) or "", "date": e.findtext("a:updated", "", ns) or e.findtext("a:published", "", ns) or "",
                    "summary": e.findtext("a:summary", "", ns) or ""})
    return out


def _parse_date(s):
    import email.utils
    try:
        return email.utils.parsedate_to_datetime(s).date()
    except Exception:
        try:
            return dt.date.fromisoformat(s[:10])
        except Exception:
            return None


def rss(e, since, seen, write, max_items=12):
    r = http(e["url"])
    if r["status"] != 200:
        raise RuntimeError(f"HTTP {r['status']}")
    items = []
    kws = [k.lower() for k in e.get("keywords") or []]
    for f in _feed_items(r["text"]):
        key = f"rss:{e['id']}:{f['guid'] or f['link']}"
        d = _parse_date(f["date"])
        if key in seen or (d and d < since):
            continue
        hay = (f["title"] + " " + to_text(f["summary"], 2000)).lower()
        if kws and not any(k in hay for k in kws):
            seen[key] = str(TODAY); continue   # off-topic: never shown
        if len(items) >= max_items:
            continue                             # left unseen, so the next run picks it up
        seen[key] = str(TODAY)
        page = http(f["link"]) if f["link"] else None
        body = to_text(page["text"], 25000) if page and page.get("status") == 200 else ""
        it = {"id": key, "kind": "newsroom", "entities": e["entities"], "grade": e["grade"], "title": f["title"],
              "date": str(d) if d else f["date"], "url": f["link"], "feed": e["url"]}
        slug = re.sub(r"[^a-z0-9]+", "-", f["title"].lower())[:60].strip("-") or "item"
        it["snapshot"] = write("rss", f"{e['id']}-{slug}", {"item": it, "fetched_at": now(), "request": e["url"],
                                                              "summary": to_text(f["summary"], 3000), "page_text": body,
                                                              "page_status": page and page.get("status")})
        items.append(it)
    return items


def federal_register(e, since, seen, write):
    items = []
    for term in e["terms"]:
        q = [("per_page", "50"), ("order", "newest"), ("conditions[term]", term), ("conditions[publication_date][gte]", str(since))]
        q += [("conditions[agencies][]", a) for a in e.get("agencies", [])]
        q += [("fields[]", f) for f in ("document_number", "title", "type", "abstract", "html_url", "publication_date", "agencies")]
        url = "https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode(q)
        r = http(url)
        if r["status"] != 200:
            raise RuntimeError(f"{term}: HTTP {r['status']}")
        for d in json.loads(r["text"]).get("results", []):
            key = f"fr:{d['document_number']}"
            if key in seen:
                continue
            seen[key] = str(TODAY)
            it = {"id": key, "kind": "federal_register", "entities": [], "grade": e["grade"], "title": d["title"], "date": d["publication_date"],
                  "doc_type": d.get("type"), "agencies": [a.get("name") for a in d.get("agencies") or []], "url": d["html_url"], "term": term}
            it["snapshot"] = write("fr", d["document_number"], {"item": it, "fetched_at": now(), "request": url, "abstract": d.get("abstract")})
            items.append(it)
    return items


def usaspending(e, since, seen, write):
    items = []
    url = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
    for group, codes in e["award_groups"].items():
        amount_field = "Loan Value" if group == "loans" else "Award Amount"
        body = {"filters": {"recipient_search_text": e["recipients"], "award_type_codes": codes,
                            "time_period": [{"start_date": str(since), "end_date": str(TODAY)}]},
                "fields": ["Award ID", "Recipient Name", amount_field, "Description", "Start Date", "Awarding Agency", "Awarding Sub Agency"],
                "limit": 100, "page": 1, "sort": amount_field, "order": "desc"}
        r = http(url, body=body)
        if r["status"] != 200:
            raise RuntimeError(f"{group}: HTTP {r['status']}")
        for a in json.loads(r["text"]).get("results", []):
            amt = a.get(amount_field) or 0
            gid = a.get("generated_internal_id") or a.get("Award ID")
            key = f"usa:{gid}"
            if key in seen or amt < e.get("min_amount_usd", 0):
                continue
            seen[key] = str(TODAY)
            it = {"id": key, "kind": "federal_award", "entities": [], "grade": e["grade"], "recipient": a.get("Recipient Name"),
                  "amount_usd": amt, "award_group": group, "agency": a.get("Awarding Agency"), "date": a.get("Start Date"),
                  "title": f"{a.get('Awarding Agency')} {group[:-1]} to {a.get('Recipient Name')}: ${amt:,.0f}",
                  "url": f"https://www.usaspending.gov/award/{gid}"}
            it["snapshot"] = write("usa", re.sub(r"[^A-Za-z0-9_-]+", "-", str(gid))[:80], {"item": it, "fetched_at": now(), "request": {"url": url, "body": body}, "award": a})
            items.append(it)
    return items


QUANT = re.compile(r"(gguf|awq|gptq|fp8|fp4|nvfp4|bf16|int4|int8|mlx|-exl2|-quant)", re.I)


def huggingface(e, since, seen, write):
    """New open-weight model repositories per lab. The repository page is the lab's own release (grade announced);
    quantized copies and non-language pipelines are skipped."""
    items = []
    keep = set(e.get("pipelines") or [])
    for org, ent in e["orgs"].items():
        url = "https://huggingface.co/api/models?" + urllib.parse.urlencode(
            {"author": org, "sort": "createdAt", "direction": "-1", "limit": "30", "full": "false"})
        r = http(url)
        if r["status"] != 200:
            raise RuntimeError(f"{org}: HTTP {r['status']}")
        for m in json.loads(r["text"]):
            mid, made = m.get("id") or m.get("modelId"), (m.get("createdAt") or "")[:10]
            if not mid or not made or dt.date.fromisoformat(made) < since:
                continue
            key = f"hf:{mid}"
            if key in seen:
                continue
            seen[key] = str(TODAY)
            if QUANT.search(mid.split("/")[-1]) or (keep and m.get("pipeline_tag") not in keep):
                continue
            it = {"id": key, "kind": "model_repo", "entities": [ent] if ent else [], "lab_on_map": bool(ent), "org": org,
                  "grade": e["grade"], "title": f"{mid} ({m.get('pipeline_tag') or 'no pipeline tag'})", "date": made,
                  "url": f"https://huggingface.co/{mid}", "request": url}
            it["snapshot"] = write("hf", mid.replace("/", "-"), {"item": it, "fetched_at": now(), "request": url, "model": m})
            items.append(it)
    return items


def _press_names(declared, e):
    """(entity id, name) pairs the press read matches in headlines: every company and investor on the map.
    The registry's `names` replaces an entity's map name where it is a common word (an empty list skips the entity)."""
    over = e.get("names") or {}
    out = []
    for x in declared.get("entities", []):
        if x.get("kind") not in ("company", "investor") or x["id"] == "rounds":
            continue
        for n in (over[x["id"]] if x["id"] in over else [x["name"]]):
            if len(n) >= 3:
                out.append((x["id"], n))
    return out


def press(e, since, seen, write, declared=None, log=None):
    """Press leads from GDELT's DOC API (public, keyless; it asks for no more than one request every five seconds).
    One query per group of names; an article is kept only when its headline names a company or investor on the map and
    a deal word, is not a question or a stock pick, and is not a copy of a headline already kept (syndicated stories).
    The time since `since` is read in windows of `window_days`, oldest first, within `budget_seconds`; the last window
    read in full is remembered (seen["press:covered_until"]), so a backfill too long for one run carries over."""
    names = _press_names(declared or {}, e)
    deal = re.compile(r"(?<![a-z0-9])(" + "|".join(e["deal_words"]) + r")(?![a-z0-9])")
    skip_title = [w.lower() for w in e.get("exclude_title", [])]
    skip_dom = tuple(d.lower() for d in e.get("exclude_domains", []))
    group = int(e.get("names_per_query", 12))
    uniq = list(dict.fromkeys(n for _, n in names))
    deadline = time.time() + float(e.get("budget_seconds", 600))
    cov = seen.get("press:covered_until")
    start = min(since, dt.date.fromisoformat(cov)) if cov else since
    step = dt.timedelta(days=int(e.get("window_days", 7)))
    windows, w0 = [], start
    while w0 <= TODAY:
        windows.append((w0, min(w0 + step, TODAY + dt.timedelta(days=1)))); w0 += step
    cap = int(e.get("max_items", 25)) * (1 if len(windows) == 1 else int(e.get("backfill_factor", 6)))
    items, errors, tried, out_of_time, gap = [], [], 0, False, False
    seen.setdefault("press:covered_until", str(start))   # a first run cut short resumes from its own start
    for ws, we in windows:
        whole = True
        for k in range(0, len(uniq), group):
            if time.time() > deadline:
                out_of_time = True; break
            chunk = uniq[k:k + group]
            q = "(" + " OR ".join(f'"{n}"' if " " in n else n for n in chunk) + ") (" + " OR ".join(e["query_words"]) + ") sourcelang:english"
            url = e["api"] + "?" + urllib.parse.urlencode({"query": q, "mode": "ArtList", "format": "json", "maxrecords": str(e.get("maxrecords", 75)),
                                                         "sort": "DateDesc", "startdatetime": ws.strftime("%Y%m%d000000"),
                                                         "enddatetime": we.strftime("%Y%m%d000000")})
            if tried:
                time.sleep(float(e.get("pause_seconds", 10)))
            tried += 1
            r = http(url, tries=1, timeout=60)
            if r["status"] != 200:   # GDELT answers 429 when asked too often from one address: wait, then try once more
                time.sleep(float(e.get("retry_seconds", 30)))
                r = http(url, tries=1, timeout=60)
            if r["status"] != 200:
                errors.append(f"HTTP {r['status']} for {ws} names {chunk[0]}..{chunk[-1]}"); whole = False; continue
            try:
                arts = json.loads(r["text"] or "{}").get("articles", [])
            except json.JSONDecodeError:
                errors.append(f"not JSON for {ws} names {chunk[0]}..: {(r['text'] or '')[:120]!r}"); whole = False; continue
            for a in arts:
                title, link, dom = (a.get("title") or "").strip(), (a.get("url") or "").strip(), (a.get("domain") or "").lower()
                key = f"press:{link}"
                if not link or key in seen:
                    continue
                t = " " + re.sub(r"[^a-z0-9$%.' ]+", " ", title.lower()) + " "
                tkey = "press:t:" + re.sub(r"[^a-z0-9]+", "", title.lower())[:120]
                ents = sorted({i for i, n in names if re.search(r"(?<![a-z0-9])" + re.escape(n.lower()) + r"(?![a-z0-9])", t)})
                off = (not ents or not deal.search(t) or "?" in title or any(w in t for w in skip_title)
                       or any(dom == d or dom.endswith("." + d) for d in skip_dom) or tkey in seen)
                if off:
                    seen[key] = str(TODAY); continue   # off-topic, an opinion piece or a syndicated copy: never shown
                if len(items) >= cap or time.time() > deadline + 120:
                    whole = False; continue              # left unseen, so a later run's window brings it back
                seen[key] = seen[tkey] = str(TODAY)
                day = (a.get("seendate") or "")[:8]
                date = f"{day[:4]}-{day[4:6]}-{day[6:8]}" if len(day) == 8 else ""
                page = http(link, tries=1, timeout=20)   # a publisher that hangs costs one short wait, not the run
                body = to_text(page["text"], 25000) if page.get("status") == 200 else ""
                it = {"id": key, "kind": "press_lead", "entities": ents, "grade": "reported", "title": title, "date": date,
                      "url": link, "publisher": a.get("domain"), "page_ok": bool(body)}
                slug = re.sub(r"[^a-z0-9]+", "-", title.lower())[:60].strip("-") or "item"
                it["snapshot"] = write("press", f"{a.get('domain') or 'press'}-{slug}", {"item": it, "fetched_at": now(), "request": url,
                                                                                        "page_text": body, "page_status": page.get("status")})
                items.append(it)
        if out_of_time:
            break
        gap = gap or not whole            # a window with a failed query is read again next run, and so is all after it
        if not gap:
            seen["press:covered_until"] = str(min(we, TODAY))
    if errors and tried and len(errors) == tried:
        raise RuntimeError("; ".join(errors)[:400])
    if log is not None and (errors or out_of_time):
        log.append(f"press: {len(errors)} of {tried} queries failed" + (f"; time budget reached, read through {seen.get('press:covered_until')}" if out_of_time else "")
                   + (": " + "; ".join(errors)[:300] if errors else ""))
    return items


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def main(argv):
    if len(argv) < 6:
        print(__doc__); return 2
    reg_p, dec_p, xbrl_p, state_p, out = argv[1:6]
    lookback = int(argv[argv.index("--lookback") + 1]) if "--lookback" in argv else None
    reg = json.load(open(reg_p)); declared = json.load(open(dec_p))
    since = since_date(lookback or reg.get("lookback_days", 3))
    state = json.load(open(state_p)) if os.path.exists(state_p) else {"seen": {}}
    seen = state["seen"]
    started = state.setdefault("reads_started", {})
    backfill = dt.date.fromisoformat(reg["backfill_since"]) if reg.get("backfill_since") else since

    def since_for(rid):
        return min(since, backfill) if rid not in started else since
    day = os.path.join(out, STAMP); os.makedirs(day, exist_ok=True)

    def write(kind, name, obj):
        rel = f"{kind}/{re.sub(r'[^A-Za-z0-9_.-]+', '-', name)}.json"
        os.makedirs(os.path.join(day, kind), exist_ok=True)
        with open(os.path.join(day, rel), "w") as f:
            json.dump(obj, f, indent=1)
        return f"snapshots/{STAMP}/{rel}"

    digest, summary, log = [], [], []

    def run(rid, fn):
        first = rid not in started
        try:
            got = fn(since_for(rid)); digest.extend(got)
            summary.append({"id": rid, "ok": True, "new": len(got), "since": str(since_for(rid)), "first_run": first})
            started[rid] = str(TODAY)   # only a read that worked counts as started, so a failed first run backfills later
        except Exception as e:
            summary.append({"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"[:400], "since": str(since_for(rid))})

    for ent, cik, name in sec_targets(declared, reg, log):
        run(f"sec:{ent}", lambda s, ent=ent, cik=cik, name=name: sec_filings(ent, cik, name, reg, s, seen, write, log))
    try:
        got, errs = sec_xbrl(declared, xbrl_p, reg, seen, write, log)
        digest.extend(got); summary.append({"id": "xbrl", "ok": not errs, "new": len(got), "errors": errs})
    except Exception as e:
        summary.append({"id": "xbrl", "ok": False, "error": f"{type(e).__name__}: {e}"[:400]})
    for e in reg["reads"]:
        if e["kind"] == "press":
            run(e["id"], lambda s, e=e: press(e, s, seen, write, declared, log)); continue
        fn = {"rss": rss, "federal_register": federal_register, "usaspending": usaspending, "huggingface": huggingface}[e["kind"]]
        run(e["id"], lambda s, e=e, fn=fn: fn(e, s, seen, write))

    # forget what is far older than any lookback, so the state file stays small
    cut = str(TODAY - dt.timedelta(days=400))
    state["seen"] = {k: v for k, v in seen.items() if v >= cut}
    state["last_run"] = now()
    meta = {"run": STAMP, "date": str(TODAY), "run_at": now(), "since": str(since), "first_runs_since": str(min(since, backfill)), "sec_user_agent_set": bool(os.environ.get("SEC_USER_AGENT")),
            "new_items": len(digest), "failed_reads": [s["id"] for s in summary if not s["ok"]], "log": log}
    json.dump({**meta, "items": digest}, open(os.path.join(day, "digest.json"), "w"), indent=1)
    json.dump({**meta, "reads": summary}, open(os.path.join(day, "summary.json"), "w"), indent=1)
    json.dump(state, open(state_p, "w"), indent=0, sort_keys=True)
    print(f"{STAMP}: {len(digest)} new item(s) since {since}; {len(meta['failed_reads'])} read(s) failed")
    for s in summary:
        if not s["ok"]:
            print("  failed:", s["id"], s.get("error") or s.get("errors"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
