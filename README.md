# The Buildout Ledger

Interactive maps of who is building what, where every line is a sourced row, and a page on which governments can cut others off. Free, no ads.

| Page | Address | Folder |
|---|---|---|
| Home: one earth, and the way into each map | [buildoutledger.com](https://buildoutledger.com) | `index.html`, `home/` |
| The AI Buildout Ledger | [buildoutledger.com/ai](https://buildoutledger.com/ai/) | `ai/` (moved from the root on 15 Nov 2026; old links forward) |
| The Tokenization Buildout Ledger | [buildoutledger.com/tokenization](https://buildoutledger.com/tokenization/) | `tokenization/` |
| Geopolitics: who can cut off whom | [buildoutledger.com/geopolitics](https://buildoutledger.com/geopolitics/) | `geopolitics/` |

## The home page

One line, one earth, three ways in. Pointing at a name turns the earth to its picture; on its own it goes round once and rests. It can be turned by hand, and a click on it opens the map it is showing.

- **AI map:** a circle for every company, set down at its head office, its area the money it touches (press reports included, as on the map). Circles can't overlap, so the largest stands on its own city and the others take the nearest free ground. Bonds, funding rounds and the data center bucket have no office, so they are left off.
- **Tokenization map:** one dot for every $100 million, in a round patch where the token's issuer is licensed. That is a legal address, not where the business or its users are.
- **Geopolitics:** the globe opens into a flat disc seen from above the North Pole. A circle for each government that has written a limit on another or faces one, larger the more of the 17 things it has a hand in. An arrow's number is how many limits are in force.

The first two figures are the maps' own headlines. Opening a map's door leaves the picture in the browser's session storage, and the map (`HAND` in each page) goes on from where the circles or dots stand; on any other visit the maps open as usual.

`home/figures.py` writes `home/figures.json` (about 5 KB) from the two ledgers; `.github/workflows/home-figures.yml` runs it whenever either ledger changes on main. `home/places.json` holds each head office and issuer's home with its source, and is edited by hand: a new company with no row there is left off the earth, and `python3 home/places.py` lists them. `home/land.json` is Natural Earth's 1:110m land (public domain). `home/earth.js` holds the projection and the placing of names, built from `home/earth.src.js` and [d3-geo](https://github.com/d3/d3-geo) (ISC licence) with `esbuild earth.src.js --bundle --minify --format=iife`.

## The AI Buildout Ledger

An interactive map of who pays whom to build AI: **[buildoutledger.com](https://buildoutledger.com)**

Every line on the map is a sourced row in `ledger.json`. Each row carries its source, a grade, an as-of date and a definition of what the figure measures. The map draws nothing that isn't in the ledger.

### How to read it

- **Four views of the same circles:** Map (sized by money, capital on the left to energy on the right), Layers (each layer as a ranked row), Circular financing (the same map with every chain of money that comes back as orders lit up; pick one to follow it deal by deal; an order paid to a company another one controls closes the circle at its owner, drawn as a ticked line because no money moves there) and Tower (pull a player and see who is exposed). A circle keeps its identity between views.
- **The tower:** the ledger decides which blocks slide and how far (orders lost over contracted backlog, passed on round by round, the linear form of DebtRank); a rigid-body engine ([Rapier](https://rapier.rs), in `ai/vendor/`) decides what falls. `node ai/tools/check_tower.mjs` checks both.
- **Layers:** applications, models, infrastructure, chips and energy, with capital (investors, lenders, bonds, governments) outside the stack.
- **Colour is the type of money:** equity, purchase commitment, capital spending, debt.
- **The line's pattern is the status:** solid means cash moved, long dashes mean signed, short dashes mean announced, dots mean press reports only.
- **Grades:** `filed` (SEC filings), `announced` (the company's own statement), `reported` (press only; shown, never added to the headline), `estimate`.
- **Headline:** equity plus purchase commitments that filings or the companies themselves state. It is gross: money is counted again at each layer it passes through, and multi-year deals count in full.
- **Scope:** rows from July 2025 on. A tie is drawn when it is at least $1B or 200 MW, or when an AI lab or hyperscaler is a counterparty.

### How it updates

A keyless collector in GitHub Actions reads SEC filings and XBRL facts, company newsroom feeds, the Federal Register, federal awards and press reports of deals (as leads) for every entity on the map, and keeps the raw text on the `ai-collect` branch. On days it finds something new, an agent run turns it into rows, rebuilds the ledger with `harness.py` and opens a pull request ([`ai/RUNBOOK.md`](ai/RUNBOOK.md)). Sourced events on entities already on the map merge on their own; new entities, new flows, layer moves, map-level events, press-only claims and anything visual wait for review (`ai/tools/classify_change.py`). Each collector run also re-audits a batch of older rows (dead sources, press-only claims a filing can now confirm, stale figures, open gaps) so fixes flow into the next run (`ai/tools/audit.py`). A weekly pass proposes map-level shifts, and changes to the loop's own sources and checks as a separate pull request that a run never merges. A separate agent that hasn't seen the work checks every new or changed row against its source (`verification.json`). A gate holds any update that moves the headline more than 5%, or any single row by $50B or more, for review before it goes live. History is append-only: revisions and corrections are logged on the row they change.

### Files

| Path | What it is |
|---|---|
| `ai/index.html` | The map (one self-contained page) |
| `ai/ledger.json` | The built ledger the map draws |
| `ai/raw/declared.json` | Every declared row with its source, revisions and corrections |
| `ai/raw/xbrl_facts.csv` | SEC XBRL facts behind the filed figures |
| `ai/verification.json` | Results of the independent source check |
| `ai/harness.py.txt` | The build, validation and gate code |
| `ai/RUNBOOK.md` | The daily and weekly runs, and what merges on its own |
| `ai/collect/` | The collector, its source list, the coverage checklist, the runs already read and the loop's log of its own misses |
| `ai/tools/` | The merge rule (`classify_change.py`), the self-audit (`audit.py`) and the publish step (`publish_run.sh`) |
| `edition/2026-11-14/` | The frozen edition cited in the launch article; never updated |
| `og.png`, `og-home.png` | Share cards for the AI map and the home page |

## The Tokenization Buildout Ledger

What is outstanding on-chain, who issues it, where it settles and what backs it: **[buildoutledger.com/tokenization](https://buildoutledger.com/tokenization/)**

### How to read it

- **One dot is $100 million, and its colour is its token.** The first five views are the same dots, sorted by a different question: *Tokens* (who issued it), *Backing* (what stands behind it), *Holders* (who holds that), *Chains* (where it lives) and *Proof* (when it was last counted, and by whom). Grey always means the record doesn't say. An open ring is an amount only its issuer states.
- **Balance sheet, left to right:** who holds the reserves, what they are, the token, and the chains it is on, for everything at once or for one token.
- **Stacked:** which tokens hold other tokens as their backing.
- **Players:** who plays more than one part: issues, distributes, tokenizes, runs a chain, keeps reserves, has a charter.
- **Headline:** two numbers, never added together. *Tokenized money* counts dollar tokens read from chain, attested by an accountant or filed. *Tokenized assets* counts funds, notes, gold and stocks on the same grades plus totals stated by the issuer, which are shown separately as issuer-stated. Where counted tokens hold each other, the overlap is netted out. Crypto-collateralised dollars (USDe, USDS) are shown and not counted.
- **Grades:** `onchain` (a public explorer read), `attested` (an accountant's report), `filed` (a regulator or SEC filing), `announced` (the company's own page or release), `reported` (press only; never counted), `estimate`.
- **Legal wrapper:** each token's own panel gives its legal form: national trust bank, other regulator, registered fund, private fund or note, bank deposit, crypto-collateralised, or no charter on the ledger.
- **Scope:** rows from January 2025. Money tokens from $1B outstanding, assets from $250M. Regulators for the US, EU, UK, Hong Kong, Singapore and the UAE. Trackers (rwa.xyz and the like) are used to find rows and are never a source for one.

### How it updates

A scheduled agent run follows `RUNBOOK.md` each day. Every reading comes from a keyless public source: an explorer API, an issuer's page or report, a regulator's site or an SEC filing index. The ledger is rebuilt with `harness.py`, the same harness as the AI map with a profile per ledger; the AI ledger rebuilds byte-identically from it. A separate agent that hasn't seen the work checks every new or changed row against its source (`verification.json`). A gate flags any update that moves either headline more than 5%, moves one token by $5B or 20%, brings in a token above $1B, changes a netting row or fails a reconciliation; flagged updates are published and the flags are logged in `raw/declared.json` (`gate_log`). History is append-only: corrections are logged on the rows they change.

### Files

| Path | What it is |
|---|---|
| `tokenization/index.html` | The map (one self-contained page) |
| `tokenization/ledger.json` | The built ledger the map draws |
| `tokenization/raw/declared.json` | Every declared row with its source, backing, gaps, corrections, verification log and gate log |
| `tokenization/raw/readings.csv` | Every balance reading: chain reads, attestations, filings and issuer statements |
| `tokenization/verification.json` | Results of the independent source checks |
| `tokenization/harness.py.txt` | The build, validation and gate code (shared with the AI map) |
| `tokenization/collect/`, `.github/workflows/tokenization-collect.yml` | The collector: a daily GitHub Actions job that reads the registry's addresses over public, keyless explorers and RPCs and commits the raw responses to the `collect` branch |
| `tokenization/RUNBOOK.md` | The daily run, step by step |
| `tokenization/tools/` | The run's helpers: what is due, adding a reading, packing rows for the verifier, merging its results, logging the gate, and the share card |

## Geopolitics

Seventeen things AI can't do without, where each one sits, and the rules by which one government can stop another from getting it: **[buildoutledger.com/geopolitics](https://buildoutledger.com/geopolitics/)**

- **A thing** is on the page when AI needs it, a handful or fewer can supply it, and it can be refused.
- **A government has a say** when the seller is based there (filled dot), or when the thing or a part of it is made there (dashed dot).
- **A limit** is a rule by which one government can stop or condition a sale. Each has a status (in force, paused, not in force yet, policy), its dates, a grade and a source. An arrow needs a named target; limits on every destination are in the list only.
- **Time to replace** is sourced where a source gives one. Hatched bars are this site's inference.
- A date that has passed is marked on the page until somebody reads the source again.
- **Inside a country:** a click on a country turns the earth to it and comes closer. Its dots fly out to the towns where each thing is run from, made or planned. A filled dot is at work, one with a dark centre is a head office, a white one is the country's own version of something others lead, a dashed one is being built or planned, and a black one is the office that writes the limits. `#US`, `#US/phoenix` and `#US/foundry` are links to a country, a place and a thing in it.

| Path | What it is |
|---|---|
| `geopolitics/index.html` | The page |
| `geopolitics/geopolitics.json` | The governments, every limit, the dates to watch and what was left off |
| `geopolitics/points.json` | The 17 things: who supplies each, where it sits, years to replace, facts with sources |
| `geopolitics/sites.json` | The places inside each country: town, what is done there, whether it is at work, being built or planned, and sources. The main ones, not every one |
| `geopolitics/shapes/` | Finer coasts and borders for each country that can be zoomed into, cut from Natural Earth (public domain). Each file matches that country's line in `VIEW` in the page |
| `geopolitics/verification.json` | Results of the second read of each source |
| `geopolitics/door.py`, `door.json` | What the home page draws; run it whenever either file above changes |
| `og-geopolitics.png` | Share card |

## Corrections

Spot a wrong row on either map? [Open a correction](../../issues/new?template=correction.yml) with the row and a source that contradicts it. Fixes are logged on the row, never silently overwritten.
