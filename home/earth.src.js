// The earth on the home page and on the geopolitics page: one way of drawing it, from a globe (flat = 0) to a flat disc seen from above the North Pole (flat = 1).
import {geoProjectionMutator, geoPath, geoDistance, geoInterpolate} from 'd3-geo';
const raw = t => { const f = (x, y) => { const cx = Math.cos(x), cy = Math.cos(y), c = cx * cy, k = 1 - t + t * Math.sqrt(2 / (1 + Math.max(c, -0.9))); return [k * cy * Math.sin(x), k * Math.sin(y)]; }; return f; };
const RAD = Math.PI / 180;
// edge: how many degrees from the centre are shown. A globe shows 90
function view(flat, edge){
  const m = geoProjectionMutator(raw), p = m(flat), e = 90 + (edge - 90) * flat, lim = (1 - flat) * Math.sin(Math.min(e, 90) * RAD) + flat * 2 * Math.sin(e / 2 * RAD);
  p.clipAngle(Math.min(e, 179) - 1e-3).precision(0.4);
  return {p, edge: e, lim,
    set(lat, lon, cx, cy, R){ p.rotate([-lon, -lat]).translate([cx, cy]).scale(R / lim); this.c = [lon, lat]; return this; },
    at(lon, lat){ const q = p([lon, lat]), d = geoDistance(this.c, [lon, lat]) / RAD; return q && d < e ? [q[0], q[1], Math.cos(d * RAD)] : null; }};
}
const unpack = L => ({type: 'MultiPolygon', coordinates: L.map(poly => poly.map(r => { const out = []; let x = 0, y = 0; for (let i = 0; i < r.length; i += 2){ x += r[i]; y += r[i + 1]; out.push([x / 10, y / 10]); } return out; }))});
// Where each name goes so that it covers no circle, no other name and no arrow: below its circle if there is room, else above, to a side or at a corner.
// items: {x, y, r, w}; paths: lists of points to keep clear of; rim: the radius of the earth, centred on 0, 0. Gives each item its offset and alignment.
const SIDES = [[0, 1], [0, -1], [1, 0], [-1, 0], [0.72, 0.72], [-0.72, 0.72], [0.72, -0.72], [-0.72, -0.72]];
function names(items, paths, rim, h){
  const box = (q, [a, b]) => { const g = q.r + 4, x = q.x + a * g + (a > 0 ? 0 : a < 0 ? -q.w : -q.w / 2), y = q.y + b * (g + h * 0.36) - h / 2; return [x - 1, y, x + q.w + 1, y + h]; };
  const cost = (q, i) => { const B = box(q, SIDES[i]); let c = i * 0.6;
    for (const o of items) if (o !== q){ const dx = o.x - Math.max(B[0], Math.min(o.x, B[2])), dy = o.y - Math.max(B[1], Math.min(o.y, B[3])), d = o.r + 1 - Math.hypot(dx, dy); if (d > 0) c += 200 + d * 4; if (o.side != null){ const P = box(o, SIDES[o.side]), ox = Math.min(B[2], P[2]) - Math.max(B[0], P[0]), oy = Math.min(B[3], P[3]) - Math.max(B[1], P[1]); if (ox > 0 && oy > 0) c += 200 + ox; } }
    for (const p of paths) for (const [x, y] of p) if (x > B[0] && x < B[2] && y > B[1] && y < B[3]) c += 5;
    for (const x of [B[0], B[2]]) for (const y of [B[1], B[3]]) if (Math.hypot(x, y) > rim - 2) c += 30; return c; };
  for (const q of items) q.side = null; const order = items.slice().sort((a, b) => b.r - a.r);
  for (let k = 0; k < 4; k++) for (const q of order){ let best = 0, low = 1e9; for (let i = 0; i < SIDES.length; i++){ const c = cost(q, i); if (c < low - 1e-6){ low = c; best = i; } } q.side = best; q.cost = low; }
  for (const q of items){ const B = box(q, SIDES[q.side]); q.lx = (B[0] + B[2]) / 2 - q.x; q.ly = (B[1] + B[3]) / 2 - q.y; }
  return items;
}
// How far an arrow bows, so that it passes no circle on its way. make(g) gives its start, its control point and its end
function clear(make, others){
  let best = null; for (const g of [1, 1.5, 0.6, 2, 0.25, 2.6]){ const [s, m, t] = make(g), points = Array.from({length: 41}, (_, i) => { const u = i / 40, v = 1 - u; return [v * v * s[0] + 2 * u * v * m[0] + u * u * t[0], v * v * s[1] + 2 * u * v * m[1] + u * u * t[1]]; }), hit = points.filter(p => others.some(o => Math.hypot(p[0] - o.x, p[1] - o.y) < (o.R || o.r) + 3)).length; if (!best || hit < best.hit) best = {g, points, hit}; if (!hit) break; }
  return best;
}
// Where along its arrow a number sits: in the middle, or as near to it as it can without touching a name or another number
function badge(points, items, h, taken){
  const ok = p => taken.every(t => Math.hypot(t[0] - p[0], t[1] - p[1]) > 23) && items.every(q => Math.abs(p[0] - q.x - q.lx) > q.w / 2 + 11 || Math.abs(p[1] - q.y - q.ly) > h / 2 + 10);
  const u = [20, 18, 22, 16, 24, 14, 26, 12, 28, 10, 8].find(i => ok(points[i])) || 20; taken.push(points[u]); return u / 40;
}
window.Earth = {badge, clear, names, view, path: geoPath, unpack, between: geoInterpolate, apart: (a, b) => geoDistance(a, b)};
