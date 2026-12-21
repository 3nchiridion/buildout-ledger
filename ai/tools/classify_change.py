#!/usr/bin/env python3
"""Decides whether a change to the AI ledger may merge on its own or waits for Derek. This is the boundary Derek approved
on 15 Dec 2026, written as code so no run can talk its way past it:

  AUTO (merges on its own)   sourced events on entities already on the map: new entity-level events, new releases,
                             new metrics, new XBRL fact rows, and revisions appended to an existing flow, each graded
                             filed or announced (a primary source), plus the bookkeeping the build writes. Since
                             21 Dec 2026 (Derek): also new press-only (reported) flows between two entities already on
                             the map, and new press-only entity-level events; they are shown and never counted.
  NEEDS DEREK                new entities, other new flows, any change to an entity (layer, parent, kind, name), map-level
                             events, other press-only rows (reported revisions, metrics and releases; estimates), edits or removals of anything already
                             published, structural lists (concepts, reference edges, corrections, ranges, stress,
                             pending close, metric defaults and checks), and any file that is not ledger data
                             (the page, images, styles, scripts: anything visual).

The harness gate (headline moves over 5%, or one row moves $50B or more) is checked separately by the workflow and also
sends a change to Derek.

Usage: python3 ai/tools/classify_change.py [--base REF] [--head REF] [--json OUT]
  Compares the two git refs (default origin/main and HEAD). Prints the decision and every reason.
  Exit 0 = AUTO, 10 = NEEDS DEREK, 1 = the change is broken (unreadable data, a row without a source)."""
import csv, io, json, subprocess, sys

DATA = {"ai/raw/declared.json", "ai/raw/xbrl_facts.csv", "ai/ledger.json", "ai/verification.json", "ai/collect/processed.json",
        "ai/collect/misses.jsonl"}
APPEND_ONLY_FILES = {"ai/collect/misses.jsonl"}   # the loop's log of its own misses: lines are only ever added
PRIMARY = {"filed", "announced"}
APPEND_ONLY = {  # list name -> (key field, required source fields)
    "events": ("id", ("source_url", "grade", "date")),
    "releases": ("id", ("source_url", "grade", "date")),
    "metrics": ("id", ("grade",)),
}
BOOKKEEPING = {"verification_addressed", "verification_pending", "known_events_since_backtest", "gaps"}
STRUCTURAL = {"concepts", "reference_edges", "corrections", "ranges", "stress", "pending_close", "metric_defaults", "metric_checks"}
FLOW_REVISION_FIELDS = {"date", "amount_usd", "amount_qualifier", "status", "grade", "title", "source_title", "source_url", "note"}


def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True)


def show(ref, path):
    r = git("show", f"{ref}:{path}")
    return r.stdout if r.returncode == 0 else None


def classify(base, head):
    auto, needs, broken = [], [], []
    files = [f for f in git("diff", "--name-only", f"{base}...{head}").stdout.split("\n") if f]
    if not files:
        files = [f for f in git("diff", "--name-only", base, head).stdout.split("\n") if f]
    for f in files:
        if f not in DATA:
            needs.append(f"file {f} is not ledger data (page, visuals, code or config wait for Derek)")
        elif f in APPEND_ONLY_FILES:
            a, b = show(base, f) or "", show(head, f) or ""
            if not b.startswith(a):
                needs.append(f"{f}: existing lines edited or removed")
            else:
                auto.append(f"{f}: {len(b[len(a):].splitlines())} line(s) added")
    if "ai/raw/declared.json" in files:
        try:
            old = json.loads(show(base, "ai/raw/declared.json") or "{}")
            new = json.loads(show(head, "ai/raw/declared.json") or "{}")
        except json.JSONDecodeError as e:
            return auto, needs, [f"declared.json does not parse: {e}"], files
        ents_old = {e["id"]: e for e in old.get("entities", [])}
        ents_new = {e["id"]: e for e in new.get("entities", [])}
        for i in sorted(set(ents_new) - set(ents_old)):
            needs.append(f"new entity {i} ({ents_new[i].get('name')}, layer {ents_new[i].get('layer')})")
        for i in sorted(set(ents_old) - set(ents_new)):
            needs.append(f"entity {i} removed")
        for i in sorted(set(ents_old) & set(ents_new)):
            if ents_old[i] != ents_new[i]:
                ch = sorted(k for k in set(ents_old[i]) | set(ents_new[i]) if ents_old[i].get(k) != ents_new[i].get(k))
                needs.append(f"entity {i} changed ({', '.join(ch)})")
        known = set(ents_new)

        fo = {f["id"]: f for f in old.get("flows", [])}
        fn = {f["id"]: f for f in new.get("flows", [])}
        for i in sorted(set(fn) - set(fo)):
            x = fn[i]
            if x.get("grade") == "reported" and x.get("payer") in ents_old and x.get("payee") in ents_old and x.get("level", "entity") == "entity" \
                    and not x.get("revisions") and all(x.get(k) for k in ("source_url", "date", "title", "definition")):
                # press-only tie between players already on the map: shown, never counted (Derek, 21 Dec 2026)
                auto.append(f"new press-only flow {i} (reported, {x.get('date')}): {x.get('title')}")
            else:
                needs.append(f"new flow {i}: {x.get('title')}")
        for i in sorted(set(fo) - set(fn)):
            needs.append(f"flow {i} removed")
        for i in sorted(set(fo) & set(fn)):
            a, b = fo[i], fn[i]
            if a == b:
                continue
            top = sorted(k for k in set(a) | set(b) if k != "revisions" and a.get(k) != b.get(k))
            if top:
                needs.append(f"flow {i} rewritten ({', '.join(top)}); a change to a published flow goes in as a revision")
                continue
            ra, rb = a.get("revisions") or [], b.get("revisions") or []
            if rb[: len(ra)] != ra:
                needs.append(f"flow {i}: an earlier revision was edited or removed")
                continue
            for r in rb[len(ra):]:
                extra = set(r) - FLOW_REVISION_FIELDS
                if not all(r.get(k) for k in ("source_url", "date", "grade", "note")):
                    broken.append(f"flow {i}: new revision needs source_url, date, grade and note")
                elif r["grade"] not in PRIMARY:
                    needs.append(f"flow {i}: revision graded {r['grade']} (press-only)")
                elif extra:
                    needs.append(f"flow {i}: revision carries fields {sorted(extra)}")
                else:
                    auto.append(f"flow {i}: revision {r['date']} ({r['grade']}): {r.get('title') or r.get('note', '')[:80]}")

        for name, (key, req) in APPEND_ONLY.items():
            o = {x[key]: x for x in old.get(name, [])}
            n = {x[key]: x for x in new.get(name, [])}
            for i in sorted(set(o) - set(n)):
                needs.append(f"{name[:-1]} {i} removed")
            for i in sorted(set(o) & set(n)):
                if o[i] != n[i]:
                    needs.append(f"{name[:-1]} {i} edited (published rows are append-only)")
            for i in sorted(set(n) - set(o)):
                x = n[i]
                miss = [k for k in req if not x.get(k)]
                if name == "metrics" and not (x.get("source_url") or x.get("corroborated_by") or x.get("grade") == "filed"):
                    miss.append("source_url")
                if miss:
                    broken.append(f"new {name[:-1]} {i} has no {', '.join(miss)}"); continue
                ents = x.get("entities") if name == "events" else [x.get("entity")] + ([x["lab"]] if x.get("lab") else [])
                unknown = [e for e in ents if e not in known]
                if unknown:
                    needs.append(f"new {name[:-1]} {i} names entities not on the map: {unknown}")
                elif x.get("grade") not in PRIMARY and not (name == "events" and x.get("grade") == "reported"):
                    needs.append(f"new {name[:-1]} {i} graded {x.get('grade')} (press-only)")
                elif name == "events" and x.get("level") != "entity":
                    needs.append(f"new event {i} is level {x.get('level')} (map-level shifts wait for Derek)")
                elif name == "events" and x.get("flow") and x["flow"] not in fn:
                    needs.append(f"new event {i} points at flow {x['flow']} that does not exist")
                else:
                    auto.append(f"new {name[:-1]} {i} ({x.get('grade')}, {x.get('date') or x.get('as_of')}): {x.get('title') or x.get('model') or x.get('metric')}")
        for name in sorted(STRUCTURAL):
            if old.get(name) != new.get(name):
                needs.append(f"{name} changed (structure waits for Derek)")
        for name in sorted(BOOKKEEPING):
            a, b = old.get(name) or [], new.get(name) or []
            if a != b:
                if name in ("gaps", "known_events_since_backtest") and b[: len(a)] != a:
                    needs.append(f"{name}: existing entries edited or removed")
                else:
                    auto.append(f"{name} updated")
        other = (set(old) | set(new)) - {"entities", "flows"} - set(APPEND_ONLY) - STRUCTURAL - BOOKKEEPING
        for name in sorted(other):
            if old.get(name) != new.get(name):
                needs.append(f"{name} changed (not a list this gate knows)")

    if "ai/raw/xbrl_facts.csv" in files:
        def rows(ref):
            t = show(ref, "ai/raw/xbrl_facts.csv") or ""
            return [tuple(r.items()) for r in csv.DictReader(io.StringIO(t))]
        a, b = rows(base), rows(head)
        if b[: len(a)] != a:
            needs.append("xbrl_facts.csv: existing rows edited, removed or reordered")
        else:
            dec = json.loads(show(head, "ai/raw/declared.json") or "{}")
            for r in b[len(a):]:
                d = dict(r)
                if f"{d.get('entity')}|{d.get('concept')}" not in dec.get("concepts", {}):
                    needs.append(f"xbrl row for a concept not on the map: {d.get('entity')} {d.get('concept')}")
                elif not (d.get("accn") and d.get("filed")):
                    broken.append(f"xbrl row without accession or filing date: {d}")
                else:
                    auto.append(f"xbrl fact {d['entity']} {d['concept']} {d['start']}..{d['end']} ({d['form']} {d['accn']})")
    return auto, needs, broken, files


def main(argv):
    base = argv[argv.index("--base") + 1] if "--base" in argv else "origin/main"
    head = argv[argv.index("--head") + 1] if "--head" in argv else "HEAD"
    auto, needs, broken, files = classify(base, head)
    decision = "BROKEN" if broken else "NEEDS_DEREK" if needs else "AUTO" if auto or files else "NO_CHANGE"
    out = {"decision": decision, "base": base, "head": head, "files": files, "auto": auto, "needs_derek": needs, "broken": broken}
    if "--json" in argv:
        json.dump(out, open(argv[argv.index("--json") + 1], "w"), indent=1)
    print(f"Decision: {decision}")
    for title, xs in (("Broken", broken), ("Waits for Derek", needs), ("May merge on its own", auto)):
        if xs:
            print(f"\n{title} ({len(xs)}):"); [print(" -", x) for x in xs]
    return {"AUTO": 0, "NO_CHANGE": 0, "NEEDS_DEREK": 10}.get(decision, 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
