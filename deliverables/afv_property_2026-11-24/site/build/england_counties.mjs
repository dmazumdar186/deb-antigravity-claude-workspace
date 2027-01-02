#!/usr/bin/env node
// One-off asset builder: the ceremonial counties of England (Lieutenancies Act 1997 grouping of the ONS districts), for the About map. 47 areas: the City of London is drawn inside Greater London.
// Input: json/administrative/eng/topo_lad.json from github.com/martinjc/UK-GeoJSON (contains OS and National Statistics data,
// Crown copyright and database right; Open Government Licence). Output: content/england_counties.json.
// All counties are written, so a new target market needs only its name in content/about.json. usage: node build/england_counties.mjs <topo_lad.json>
import { readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const topo = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const geoms = Object.values(topo.objects)[0].geometries;
const { scale: [sx, sy], translate: [tx, ty] } = topo.transform;
const P = JSON.parse(readFileSync(join(ROOT, 'content', 'england_map.json'), 'utf8')).projection; // same projection as the home map
const proj = ([lon, lat]) => [(lon - P.lon0) * P.k * P.s, (P.lat1 - lat) * P.s];

const SHIRE = { 11: 'Buckinghamshire', 12: 'Cambridgeshire', 16: 'Cumbria', 17: 'Derbyshire', 18: 'Devon', 19: 'Dorset', 21: 'East Sussex', 22: 'Essex', 23: 'Gloucestershire', 24: 'Hampshire', 26: 'Hertfordshire', 29: 'Kent', 30: 'Lancashire', 31: 'Leicestershire', 32: 'Lincolnshire', 33: 'Norfolk', 34: 'Northamptonshire', 36: 'North Yorkshire', 37: 'Nottinghamshire', 38: 'Oxfordshire', 40: 'Somerset', 41: 'Staffordshire', 42: 'Suffolk', 43: 'Surrey', 44: 'Warwickshire', 45: 'West Sussex', 47: 'Worcestershire' };
const G = (county, names) => names.split('|').map((n) => [n, county]);
const NAMED = Object.fromEntries([
  ...G('County Durham', 'Hartlepool|Stockton-on-Tees|Darlington|County Durham'), ...G('North Yorkshire', 'Middlesbrough|Redcar and Cleveland|York'),
  ...G('Cheshire', 'Halton|Warrington|Cheshire East|Cheshire West and Chester'), ...G('Lancashire', 'Blackburn with Darwen|Blackpool'),
  ...G('East Riding of Yorkshire', 'Kingston upon Hull, City of|East Riding of Yorkshire'), ...G('Lincolnshire', 'North East Lincolnshire|North Lincolnshire'),
  ...G('Derbyshire', 'Derby'), ...G('Leicestershire', 'Leicester'), ...G('Rutland', 'Rutland'), ...G('Nottinghamshire', 'Nottingham'), ...G('Herefordshire', 'Herefordshire, County of'),
  ...G('Shropshire', 'Telford and Wrekin|Shropshire'), ...G('Staffordshire', 'Stoke-on-Trent'), ...G('Somerset', 'Bath and North East Somerset|North Somerset'), ...G('Bristol', 'Bristol, City of'),
  ...G('Gloucestershire', 'South Gloucestershire'), ...G('Devon', 'Plymouth|Torbay'), ...G('Dorset', 'Bournemouth|Poole'), ...G('Wiltshire', 'Swindon|Wiltshire'), ...G('Cambridgeshire', 'Peterborough'),
  ...G('Bedfordshire', 'Luton|Bedford|Central Bedfordshire'), ...G('Essex', 'Southend-on-Sea|Thurrock'), ...G('Kent', 'Medway'), ...G('Berkshire', 'Bracknell Forest|West Berkshire|Reading|Slough|Windsor and Maidenhead|Wokingham'),
  ...G('Buckinghamshire', 'Milton Keynes'), ...G('East Sussex', 'Brighton and Hove'), ...G('Hampshire', 'Portsmouth|Southampton'), ...G('Isle of Wight', 'Isle of Wight'), ...G('Cornwall', 'Cornwall|Isles of Scilly'), ...G('Northumberland', 'Northumberland'),
  ...G('Greater Manchester', 'Bolton|Bury|Manchester|Oldham|Rochdale|Salford|Stockport|Tameside|Trafford|Wigan'), ...G('Merseyside', 'Knowsley|Liverpool|St. Helens|Sefton|Wirral'),
  ...G('South Yorkshire', 'Barnsley|Doncaster|Rotherham|Sheffield'), ...G('Tyne and Wear', 'Newcastle upon Tyne|North Tyneside|South Tyneside|Sunderland|Gateshead'),
  ...G('West Midlands', 'Birmingham|Coventry|Dudley|Sandwell|Solihull|Walsall|Wolverhampton'), ...G('West Yorkshire', 'Bradford|Calderdale|Kirklees|Leeds|Wakefield')
]);
const countyOf = (p) => p.LAD13CD.startsWith('E09') ? 'Greater London' : NAMED[p.LAD13NM] || (p.LAD13CD.startsWith('E07') ? SHIRE[p.LAD13CDO.slice(0, 2)] : null);

const abs = topo.arcs.map((a) => { let x = 0, y = 0; return a.map(([dx, dy]) => { x += dx; y += dy; return [x * sx + tx, y * sy + ty]; }); });
function dp(pts, eps) {
  if (pts.length < 3) return pts;
  const keep = new Uint8Array(pts.length); keep[0] = keep[pts.length - 1] = 1; const stack = [[0, pts.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop(), [ax, ay] = pts[a], [bx, by] = pts[b], dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy); let max = 0, idx = -1;
    for (let i = a + 1; i < b; i++) { const e = len < 1e-9 ? Math.hypot(pts[i][0] - ax, pts[i][1] - ay) : Math.abs(dy * pts[i][0] - dx * pts[i][1] + bx * ay - by * ax) / len; if (e > max) { max = e; idx = i; } }
    if (max > eps) { keep[idx] = 1; stack.push([a, idx], [idx, b]); }
  }
  return pts.filter((_, i) => keep[i]);
}
const simple = abs.map((a) => dp(a.map(proj), 0.3));
const polys = (g) => g.type === 'Polygon' ? [g.arcs] : g.arcs || [];
const groups = {}; const missing = [];
for (const g of geoms) { const c = countyOf(g.properties); if (!c) { missing.push(g.properties.LAD13NM); continue; } (groups[c] ||= []).push(g); }
if (missing.length) throw new Error('districts with no county: ' + missing.join(', '));
// dissolve: an arc used once inside a county is on its boundary; stitch those arcs into rings by shared topology end points
const key = (p) => p.map((n) => n.toFixed(7)).join();
function rings(gs) {
  const use = new Map(); for (const g of gs) for (const p of polys(g)) for (const r of p) for (const i of r) { const k = i < 0 ? ~i : i; use.has(k) ? use.delete(k) : use.set(k, i); }
  // district rings are not all wound the same way, so stitch the arcs as undirected edges
  const at = new Map(), ends = (i) => [key(abs[i][0]), key(abs[i][abs[i].length - 1])], out = [], left = new Set();
  for (const k of use.keys()) { left.add(k); for (const e of ends(k)) (at.get(e) || at.set(e, []).get(e)).push(k); }
  for (const first of left) {
    left.delete(first); const [s, e] = ends(first); let pts = simple[first].slice(), cur = e;
    while (cur !== s) {
      const nx = at.get(cur).find((k) => left.has(k)); if (nx === undefined) throw new Error('open ring');
      left.delete(nx); const [a, b] = ends(nx); const fwd = a === cur; pts = pts.concat((fwd ? simple[nx] : simple[nx].slice().reverse()).slice(1)); cur = fwd ? b : a;
    }
    out.push(pts);
  }
  return out;
}
const area = (pts) => { let s = 0; pts.forEach(([x1, y1], i) => { const [x2, y2] = pts[(i + 1) % pts.length]; s += x1 * y2 - x2 * y1; }); return Math.abs(s / 2); };
const f = (n) => Math.round(n * 10) / 10;
const path = (rs) => rs.map((r) => 'M' + r.map(([x, y]) => `${f(x)} ${f(y)}`).join('L') + 'Z').join('');
const inside = (pt, rs) => rs.reduce((odd, r) => { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) if ((r[i][1] > pt[1]) !== (r[j][1] > pt[1]) && pt[0] < (r[j][0] - r[i][0]) * (pt[1] - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]) c = !c; return odd !== c; }, false);
const counties = {}, geo = {};
for (const c of Object.keys(groups).sort()) {
  const all = rings(groups[c]), rs = all.filter((r) => area(r) > 0.4), big = rs.reduce((a, b) => area(a) > area(b) ? a : b); geo[c] = rs;
  const xs = big.map((p) => p[0]), ys = big.map((p) => p[1]);
  counties[c] = { d: path(rs), c: [f((Math.min(...xs) + Math.max(...xs)) / 2), f((Math.min(...ys) + Math.max(...ys)) / 2)] };
}
const england = path(rings(geoms).filter((r) => area(r) > 0.4)); // same arcs as the counties, so the edges coincide
// verification: known towns [lon, lat] must fall in exactly the county they are in
const TOWNS = { Buckinghamshire: [[-0.81, 51.816], [-0.76, 52.04]], Cumbria: [[-2.94, 54.89], [-3.49, 54.42]], 'Greater London': [[-0.1276, 51.507], [-0.25, 51.53]], Somerset: [[-3.10, 51.015], [-2.36, 51.38]], Suffolk: [[1.155, 52.06], [1.58, 52.207]], 'West Midlands': [[-1.90, 52.48], [-1.51, 52.408]], Oxfordshire: [[-1.257, 51.752]], Norfolk: [[1.297, 52.63]], Warwickshire: [[-1.585, 52.282]], Devon: [[-3.53, 50.72]], Lancashire: [[-2.70, 53.76]], Berkshire: [[-0.97, 51.455]], Kent: [[1.08, 51.28]] };
for (const [c, ts] of Object.entries(TOWNS)) for (const t of ts) { const hit = Object.keys(geo).filter((k) => inside(proj(t), geo[k])); if (hit.length !== 1 || hit[0] !== c) throw new Error(`boundary check failed: ${t} expected ${c}, got ${hit}`); }
if (Object.keys(counties).length !== 47) throw new Error("county count " + Object.keys(counties).length);
writeFileSync(join(ROOT, 'content', 'england_counties.json'), JSON.stringify({ source: 'UK-GeoJSON (martinjc), local authority districts 2013 grouped into ceremonial counties; contains OS and National Statistics data, Crown copyright and database right (OGL)', england, counties }));
console.log(`england_counties.json: ${Object.keys(counties).length} counties, ${geoms.length} districts, ${Object.values(TOWNS).flat().length} town checks passed; ${JSON.stringify(counties).length} bytes`);
