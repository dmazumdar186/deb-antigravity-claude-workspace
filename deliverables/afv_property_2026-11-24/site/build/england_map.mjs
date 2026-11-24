#!/usr/bin/env node
// One-off asset builder: England outline for the home "Where we work" map.
// Input: the European Electoral Regions TopoJSON from github.com/martinjc/UK-GeoJSON (json/electoral/gb/topo_eer.json,
// Contains OS data, Crown copyright and database right; Open Government Licence). Output: content/england_map.json
// (SVG path data + the projection), which build.mjs reads to draw the map and place the 11 areas by latitude/longitude.
// usage: node build/england_map.mjs <topo_eer.json>
import { readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const topo = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const obj = topo.objects[Object.keys(topo.objects)[0]];
const { scale: [sx, sy], translate: [tx, ty] } = topo.transform;

// projection: equirectangular with the x axis scaled by cos(53.5 deg) (good enough for England at this size)
const LON0 = -6, LAT1 = 55.9, K = Math.cos((53.5 * Math.PI) / 180), S = 50; // 50 units per degree of latitude
const W = Math.round((2.0 - LON0) * K * S), H = Math.round((LAT1 - 49.85) * S);
const proj = ([lon, lat]) => [(lon - LON0) * K * S, (LAT1 - lat) * S];

const arcs = topo.arcs.map((a) => { let x = 0, y = 0; return a.map(([dx, dy]) => { x += dx; y += dy; return proj([x * sx + tx, y * sy + ty]); }); });

// Douglas-Peucker per arc (shared arcs simplify identically, so neighbouring regions still meet)
function dp(pts, eps) {
  if (pts.length < 3) return pts;
  const keep = new Uint8Array(pts.length); keep[0] = keep[pts.length - 1] = 1;
  const stack = [[0, pts.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop(); const [ax, ay] = pts[a], [bx, by] = pts[b];
    const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1e-9; let max = 0, idx = -1;
    for (let i = a + 1; i < b; i++) { const d = Math.abs(dy * pts[i][0] - dx * pts[i][1] + bx * ay - by * ax) / len; if (d > max) { max = d; idx = i; } }
    if (max > eps && idx > 0) { keep[idx] = 1; stack.push([a, idx], [idx, b]); }
  }
  return pts.filter((_, i) => keep[i]);
}
const simple = arcs.map((a) => dp(a, 0.7));
const arcPts = (i) => (i < 0 ? simple[~i].slice().reverse() : simple[i]);
const ring = (r) => { const out = []; r.forEach((i, k) => { const p = arcPts(i); out.push(...(k ? p.slice(1) : p)); }); return out; };
const polys = (g) => (g.type === 'Polygon' ? [g.arcs] : g.type === 'MultiPolygon' ? g.arcs : []);
const area = (pts) => { let s = 0; for (let i = 0; i < pts.length; i++) { const [x1, y1] = pts[i], [x2, y2] = pts[(i + 1) % pts.length]; s += x1 * y2 - x2 * y1; } return Math.abs(s / 2); };
const f = (n) => Math.round(n * 10) / 10;
// clamp to a band just outside the view (Scotland's north is never visible), round, drop repeats
const clampPts = (pts) => pts.map(([x, y]) => [f(Math.max(-4, Math.min(W + 4, x))), f(Math.max(-4, Math.min(H + 4, y)))]).filter((p, i, a) => !i || p[0] !== a[i - 1][0] || p[1] !== a[i - 1][1]);
const d = (pts) => { const c = clampPts(pts); return c.length < 3 ? '' : 'M' + c.map(([x, y]) => `${x} ${y}`).join('L') + 'Z'; };

const isEng = (g) => String(g.properties.EER13CD).startsWith('E');
function fillPath(geoms, minArea) {
  const parts = [];
  for (const g of geoms) for (const p of polys(g)) { const outer = ring(p[0]); if (area(outer) < minArea) continue; parts.push(d(outer)); }
  return parts.join('');
}
const eng = obj.geometries.filter(isEng), rest = obj.geometries.filter((g) => !isEng(g));
// outline = arcs used by exactly one England region (coast + the borders with Wales and Scotland), dropping tiny islands
const uses = new Map();
for (const g of eng) for (const p of polys(g)) for (const r of p) for (const i of r) { const k = i < 0 ? ~i : i; uses.set(k, (uses.get(k) || 0) + 1); }
const engFill = fillPath(eng, 6), restFill = fillPath(rest, 30);
// stroke only arcs whose bounding box is not a tiny island
const outline = [...uses].filter(([, n]) => n === 1).map(([k]) => simple[k]).filter((a) => { const xs = a.map((p) => p[0]), ys = a.map((p) => p[1]); return Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys) > 1.2; })
  .map((a) => 'M' + a.map(([x, y]) => `${f(x)} ${f(y)}`).join('L')).join('');
const out = { source: 'UK-GeoJSON (martinjc), European Electoral Regions; contains OS data, Crown copyright and database right (OGL)', projection: { lon0: LON0, lat1: LAT1, k: K, s: S }, viewBox: [0, 0, W, H], england: engFill, outline, rest: restFill };
writeFileSync(join(ROOT, 'content', 'england_map.json'), JSON.stringify(out));
console.log(`england_map.json: ${W}x${H}, england ${engFill.length} chars, outline ${outline.length}, rest ${restFill.length}`);
