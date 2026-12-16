#!/usr/bin/env python3
"""The AI map's self-audit: re-checks older records on every collector run and lists what the loop should repair.
Runs in GitHub Actions right after the collector (open network, no model, no cost) and writes beside the collector's
snapshots on the ai-collect branch. It never edits the ledger: the next daily run reads audit.json and fixes what it can
under the merge rule; everything else goes to the weekly pass for Derek.

Every run it:
  1. Rotates through published rows (flows, flow revisions, events, releases, metrics), oldest-checked first, a batch at a
     time, so over a few weeks every row is checked again: is the source page still there, and does the row carry a
     source and a grade at all.
  2. For each press-only or estimated row in the batch (grade reported or estimate) and each open gap, searches SEC
     full-text search for a filing that could now confirm it from a primary source, and keeps the hits' text.
  3. Lists metrics whose newest value is older than a quarter plus filing time (stale), closes in pending_close whose
     expected date has passed, and every open gap.
  4. Measures the hole: days since the last published run, and whether each collector read has looked back that far.
  5. Logs the loop's own misses: reads that failed in most recent runs, dead source links, items left unprocessed.
  6. Lists the open items of ai/collect/coverage.json.

Usage: python3 ai/tools/audit.py DECLARED.json LEDGER.json REGISTRY.json COVERAGE.json PROCESSED.json \
         COLLECT_DIR RUN_DIR [--batch N] [--no-network]
  COLLECT_DIR is the checked-out ai-collect branch (state.json, audit_state.json, snapshots/); RUN_DIR is this run's
  snapshots/<run> folder. Writes RUN_DIR/audit.json and RUN_DIR/audit/*.json; updates COLLECT_DIR/audit_state.json.
Standard library only."""
import datetime as dt, glob, json, os, re, sys, urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "collect"))
import collector as C  # http(), to_text(), now(): one HTTP client with the SEC user agent

TODAY = dt.date.today()
STALE_DAYS = {"revenue_quarter": 140, "backlog": 140, "purchase_commitments": 140}   # a quarter + filing time
STALE_DEFAULT = 200
PRIMARY_HOSTS = ("sec.gov", "federalregister.gov", "usaspending.gov", "ferc.gov", "energy.gov", "nrc.gov", "eia.gov")


def rows_of(d):
    """Every published row the audit rotates through, with a stable key."""
    out = []
    for f in d.get("flows", []):
        out.append((f"flow:{f['id']}", "flow", f))
        for i, r in enumerate(f.get("revisions") or []):
            out.append((f"rev:{f['id']}:{i}", "revision", {**r, "_flow": f["id"], "payer": f.get("payer"), "payee": f.get("payee")}))
    for name in ("events", "releases", "metrics"):
        for x in d.get(name, []):
            out.append((f"{name[:-1]}:{x['id']}", name[:-1], x))
    return out


def names_for(row, ents):
    ids = [row.get(k) for k in ("payer", "payee", "entity", "lab")] + list(row.get("entities") or [])
    return [ents[i] for i in dict.fromkeys(i for i in ids if i in ents)]


def fts(q, since, forms="8-K,8-K/A,10-Q,10-K,S-1,S-1/A,424B2,6-K,20-F"):
    url = "https://efts.sec.gov/LATEST/search-index?" + urllib.parse.urlencode(
        {"q": q, "forms": forms, "dateRange": "custom", "startdt": str(since), "enddt": str(TODAY)})
    r = C.http(url, sec=True)
    if r["status"] != 200:
        return url, None, f"HTTP {r['status']}"
    hits = []
    for h in json.loads(r["text"]).get("hits", {}).get("hits", [])[:5]:
        s = h.get("_source", {}); adsh, _, fname = h.get("_id", "").partition(":")
        cik = (s.get("ciks") or [""])[0].lstrip("0")
        doc = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}" if cik and adsh and fname else ""
        hits.append({"form": s.get("form"), "filed": s.get("file_date"), "filer": (s.get("display_names") or [""])[0], "url": doc})
    return url, hits, None


def main(argv):
    if len(argv) < 8:
        print(__doc__); return 2
    dec_p, led_p, reg_p, cov_p, proc_p, collect, run_dir = argv[1:8]
    batch = int(argv[argv.index("--batch") + 1]) if "--batch" in argv else 30
    net = "--no-network" not in argv
    d = json.load(open(dec_p)); led = json.load(open(led_p)); reg = json.load(open(reg_p))
    cov = json.load(open(cov_p)); processed = set(json.load(open(proc_p))["processed"])
    st_p = os.path.join(collect, "audit_state.json")
    st = json.load(open(st_p)) if os.path.exists(st_p) else {"checked": {}, "dead": {}}
    os.makedirs(os.path.join(run_dir, "audit"), exist_ok=True)
    run = os.path.basename(run_dir.rstrip("/"))
    ents = {e["id"]: e["name"] for e in d.get("entities", [])}
    items = []

    def add(check, lane, subject, detail, **kw):
        items.append({"check": check, "lane": lane, "subject": subject, "detail": detail, **kw})

    def keep(name, obj):
        rel = f"audit/{re.sub(r'[^A-Za-z0-9_.-]+', '-', name)[:120]}.json"
        json.dump(obj, open(os.path.join(run_dir, rel), "w"), indent=1)
        return f"snapshots/{run}/{rel}"

    # 1-2. rotate through published rows
    allrows = rows_of(d)
    order = sorted(allrows, key=lambda r: (st["checked"].get(r[0], ""), r[0]))
    for key, kind, row in order[:batch]:
        st["checked"][key] = str(TODAY)
        if not row.get("source_url") and kind != "metric":
            add("no-source", "derek", key, "Published row has no source_url.")
        if not row.get("grade"):
            add("no-grade", "derek", key, "Published row has no grade.")
        url = row.get("source_url")
        if net and url:
            r = C.http(url, tries=2)
            ok = r and r.get("status") and r["status"] < 400
            if not ok:
                n = st["dead"].get(url, 0) + 1; st["dead"][url] = n
                if n >= 2:   # dead twice in a row before it counts
                    add("dead-source", "derek", key, f"Source page answered {r and r.get('status')} on {n} checks: {url}", url=url)
            else:
                st["dead"].pop(url, None)
        if row.get("grade") in ("reported", "estimate"):
            names = names_for(row, ents)
            since = dt.date.fromisoformat((row.get("date") or row.get("as_of") or "2025-01-01")[:10]) - dt.timedelta(days=7)
            ev = None
            if net and names:
                q = " ".join(f'"{n}"' for n in names[:2])
                url_q, hits, err = fts(q, since)
                if hits:
                    ev = keep(f"fts-{key}", {"row": key, "query": q, "request": url_q, "fetched_at": C.now(), "hits": hits})
                elif err:
                    add("search-failed", "auto", key, f"SEC full-text search failed ({err}).")
            add("press-only", "auto" if ev else "derek", key,
                f"Graded {row.get('grade')}. " + ("SEC filings that may confirm it from a primary source: see evidence. If one does, append a "
                 "revision (flow) or add a filed/announced row citing it; replacing the published row itself waits for Derek."
                 if ev else "No primary confirmation found yet."), evidence=ev, names=names)

    # 3. stale metrics, overdue closes, open gaps
    latest = {}
    for m in d.get("metrics", []):
        k = (m["entity"], m["metric"])
        if m.get("as_of", "") > latest.get(k, {}).get("as_of", ""):
            latest[k] = m
    for (ent, metric), m in sorted(latest.items()):
        age = (TODAY - dt.date.fromisoformat(m["as_of"][:10])).days
        if age > STALE_DAYS.get(metric, STALE_DEFAULT):
            add("stale-metric", "auto", f"{ent}:{metric}", f"Newest value is as of {m['as_of']} ({age} days). Look for the next filed or announced figure.")
    for p in d.get("pending_close", []):
        add("pending-close", "derek", p["flow"], f"Signed {p['signed']}, expected {p['expected']}. Evidence of close: {p['close_evidence']}.")
    for g in d.get("gaps", []):
        add("gap", "derek", g["topic"], g["note"][:400])

    # 4. the hole since the last published run
    asof = max((r.get("as_of", "") for r in led.get("runs", [])), default="") or led.get("as_of", "")
    hole_days = (TODAY - dt.date.fromisoformat(asof[:10])).days if asof else None
    state = json.load(open(os.path.join(collect, "state.json"))) if os.path.exists(os.path.join(collect, "state.json")) else {}
    started = state.get("reads_started", {})
    summaries = sorted(glob.glob(os.path.join(collect, "snapshots", "*", "summary.json")))
    looked_back = {}
    for s in summaries:
        for r in json.load(open(s)).get("reads", []):
            if r.get("ok") and r.get("since"):
                looked_back[r["id"]] = min(looked_back.get(r["id"], r["since"]), r["since"])
    short = sorted(i for i, since in looked_back.items() if asof and since > asof[:10])
    hole = {"last_published_asof": asof, "days": hole_days, "reads_started": len(started),
            "reads_not_back_to_last_run": short}
    if hole_days and hole_days > 2:
        add("hole", "auto", "since-last-run", f"Map data is as of {asof} ({hole_days} days). Unprocessed collector runs carry the backfill; "
            f"{len(short)} read(s) have not looked back that far yet.", reads=short)

    # 5. the loop's own misses
    recent = summaries[-5:]
    fails = {}
    for s in recent:
        for r in json.load(open(s)).get("reads", []):
            if not r.get("ok"):
                fails.setdefault(r["id"], []).append(r.get("error") or r.get("errors"))
    misses = []
    for rid, errs in sorted(fails.items()):
        if len(errs) >= 3:
            misses.append({"kind": "read-failing", "read": rid, "runs_failed": len(errs), "of": len(recent), "last_error": str(errs[-1])[:300]})
    unproc = [os.path.basename(os.path.dirname(s)) for s in summaries if os.path.basename(os.path.dirname(s)) not in processed]
    if len(unproc) > 3:
        misses.append({"kind": "backlog", "detail": f"{len(unproc)} collector runs not yet processed by a daily run", "oldest": unproc[0]})
    for it in items:
        if it["check"] == "dead-source":
            misses.append({"kind": "dead-source", "row": it["subject"], "url": it.get("url")})

    # 6. coverage
    open_topics = [t for t in cov.get("topics", []) if t.get("status") != "covered"]

    auto = [i for i in items if i["lane"] == "auto"]
    out = {"run": run, "date": str(TODAY), "batch": batch, "rows_total": len(allrows),
           "rows_never_checked": sum(1 for k, _, _ in allrows if k not in st["checked"]),
           "hole": hole, "items": items, "auto_count": len(auto), "derek_count": len(items) - len(auto),
           "misses": misses, "coverage_open": [{"id": t["id"], "status": t["status"], "lane": t.get("lane")} for t in open_topics],
           "entity_candidates": [c["name"] for c in cov.get("entity_candidates", [])]}
    json.dump(out, open(os.path.join(run_dir, "audit.json"), "w"), indent=1)
    st["checked"] = {k: v for k, v in st["checked"].items() if any(k == r[0] for r in allrows)}
    json.dump(st, open(st_p, "w"), indent=0, sort_keys=True)
    print(f"audit {run}: {len(items)} item(s), {len(auto)} the daily run can fix, {len(misses)} miss(es); "
          f"{out['rows_never_checked']} of {len(allrows)} rows not yet re-checked; hole {hole_days} days")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
