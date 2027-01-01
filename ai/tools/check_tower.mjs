// Checks the tower in ai/index.html. Run: node ai/tools/check_tower.mjs
// 1. The money: hits for three pulls against sums done by hand from the ledger's rows.
// 2. The physics: every single pull and every pair from one level, at three thresholds, against the textbook rule
//    (a level holds while the centre of the weight above it lies over the blocks that carry it).
import fs from 'node:fs';
const at = p => new URL(p, import.meta.url), page = fs.readFileSync(at('../index.html'), 'utf8'), L = JSON.parse(fs.readFileSync(at('../ledger.json')));
const cut = (a, b) => page.slice(page.indexOf(a), page.indexOf(b)), lib = cut('/* ---------- who is exposed', '/* ---------- the tower on the page');
const {stressModel, makeSim, planMoves} = new Function(lib + ';return {stressModel, makeSim, planMoves}')(), R = (await import(at('../vendor/rapier3d-deterministic-compat-0.19.3.js'))).default; await R.init();
const F = L.flows.filter(f => ['equity', 'purchase_commitment', 'debt'].includes(f.type)), base = {}, by = k => (x, y) => x[k] < y[k] ? -1 : 1;
for (const o of [...L.observations].sort(by('period_end'))) if (o.metric === 'rpo') base[o.subject] = {kind: 'backlog', v: o.value_usd, asof: o.period_end};
for (const m of [...L.metrics].sort(by('as_of'))) if (m.metric === 'backlog' && !(base[m.entity] && base[m.entity].asof > m.as_of)) base[m.entity] = {kind: 'backlog', v: m.value, asof: m.as_of};
for (const id of L.stress.revenue_year){ const q = L.observations.filter(o => o.subject === id && o.metric === 'revenue' && o.period_start).sort(by('period_end')).slice(-4); base[id] = {kind: 'revenue', v: q.reduce((t, o) => t + o.value_usd, 0), asof: q[3].period_end}; }
const bills = Object.fromEntries(L.metrics.filter(m => m.metric === 'purchase_commitments').sort(by('as_of')).map(m => [m.entity, {v: m.value, asof: m.as_of}])), model = p => stressModel(F, base, bills, new Set(p));
// a by-hand sum: unpaid orders from the pulled player over the stated backlog
const owed = (from, to) => F.filter(f => f.payer === from && f.payee === to && f.type === 'purchase_commitment' && f.status !== 'cash_moved').reduce((t, f) => t + (f.amount_usd || 0), 0); let bad = 0;
for (const [p, to] of [['openai', 'oracle'], ['openai', 'microsoft'], ['meta', 'coreweave']]){ const hand = owed(p, to) / base[to].v, got = model([p]).h[to], ok = Math.abs(hand - got) < 0.005; bad += !ok; console.log(`${p} pulled, ${to}: by hand ${(hand * 100).toFixed(1)}%, page ${(got * 100).toFixed(1)}%${ok ? '' : '  DIFFERENT'}`); }
const tot = {}, N = {capital: 3, models: 3, infrastructure: 9, chips: 6, energy: 3}, E = Object.fromEntries(L.entities.map(e => [e.id, e])), cand = {}, blocks = []; let row = 0;
for (const f of L.flows) if (['equity', 'purchase_commitment', 'debt', 'capex'].includes(f.type)) for (const i of [f.payer, f.payee]) tot[i] = (tot[i] || 0) + (f.amount_usd || 0);
for (const id in tot) if (E[id].kind !== 'product' && E[id].kind !== 'sink' && tot[id]) (cand[E[id].layer || 'capital'] ||= []).push(id);
for (const b in N){ const l = cand[b].sort((x, y) => tot[y] - tot[x]).slice(0, N[b]); for (let i = 0; i < l.length; i += 3){ l.slice(i, i + 3).forEach((id, k) => blocks.push({id, row, slot: [0, -1, 1][k]})); row++; } }
const pulls = [...blocks.map(b => [b.id]), ...blocks.flatMap(a => blocks.filter(b => a.row === b.row && a.slot < b.slot).map(b => [a.id, b.id]))]; let n = 0, same = 0;
for (const thr of [0.34, 0.5, 0.67]) for (const p of pulls){
  const res = model(p), rule = makeSim(R, blocks, {jit: () => 0}), sim = makeSim(R, blocks);
  for (const id of p) rule.B[id].st = 'pulled'; for (const id in res.info){ const b = rule.B[id], h = res.h[id]; if (!b || h < 0.02) continue; if (h >= thr) b.st = 'out'; else { const s = (b.row % 2 ? 1 : -1) * h * 1.5, t = b.body.translation(); b.body.setTranslation({x: t.x + b.ax[0] * s, y: t.y, z: t.z + b.ax[1] * s}, true); } }
  for (let i = 0; i < 90; i++) sim.step(); sim.done = true; planMoves(sim, res, p, thr); for (let i = 0; i < 6000 && !sim.done; i++) sim.step();
  const tips = rule.margin().d < 0, went = blocks.some(b => sim.state(b.id) === 'down') || sim.lean() > 5; n++; if (tips === went) same++; else console.log(`  ${p.join(' + ')} at ${thr}: the rule says it ${tips ? 'tips' : 'holds'}, the physics says it ${went ? 'tips' : 'holds'}`); rule.free(); sim.free();
}
console.log(`physics and balance rule agree in ${same} of ${n} pulls`); process.exit(bad ? 1 : 0);
