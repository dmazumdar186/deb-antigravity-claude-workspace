// Every sentence on the About page must appear word for word in the client's approved spec PDF, in the spec's section order.
// Compares content/about.json AND the built public/about.html with research/spec/*.pdf. Run on demand (not a build gate: AFV may later edit its copy).
// usage: node qa/spec_about.mjs [spec.pdf]
import { existsSync, readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
const Q = dirname(fileURLToPath(import.meta.url));
const pdf = process.argv[2] || join(Q, '..', 'research', 'spec', 'AFVPS-SPEC-WEB-002-R01.pdf');
if (!existsSync(pdf)) { console.log(`SKIP: client spec not on this machine (${pdf}). It is kept out of this public repo; copy it from the client's email to run this check.`); process.exit(0); }
const norm = (s) => s.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/[’‘]/g, "'").replace(/[›\u00a0\s-]+/g, ' ').trim().toLowerCase();
const run = (a) => { const r = spawnSync('pdftotext', [...a, pdf, '-'], { encoding: 'utf8' }); if (r.status !== 0) throw new Error('pdftotext failed'); return norm(r.stdout.replace(/\f/g, ' ')); };
const spec = [run([]), run(['-layout']), run(['-raw'])];
const a = JSON.parse(readFileSync(join(Q, '..', 'site', 'content', 'about.json'), 'utf8'));
const html = norm(readFileSync(join(Q, '..', 'site', 'public', 'about.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, ' ').replace(/<[^>]+>/g, ' '));
const SKIP = new Set(['title:top', 'description', 'img', 'href', 'photo', 'photo_alt', '_note', '_items_note']);
const out = [];
const walk = (v, k, path) => { if (typeof v === 'string') { if (v && !SKIP.has(k)) out.push([path, v]); } else if (Array.isArray(v)) v.forEach((x, i) => walk(x, k, `${path}[${i}]`)); else if (v && typeof v === 'object') for (const [kk, x] of Object.entries(v)) walk(x, path === '' && kk === 'title' ? 'title:top' : kk, path ? `${path}.${kk}` : kk); };
walk(a, '', '');
const hasT = !!html.includes(norm(a.testimonials.heading));
let bad = 0, last = -1;
for (const [p, t] of out) {
  const n = norm(t);
  if (!spec.some((s) => s.includes(n))) { bad++; console.log(`FAIL not in spec: ${p}: ${t.slice(0, 90)}`); }
  if (p.startsWith('testimonials') && !hasT) continue; // hidden until a genuine testimonial exists
  if (!html.includes(n)) { bad++; console.log(`FAIL not on page: ${p}: ${t.slice(0, 90)}`); }
}
for (const k of ['hero', 'story', 'mission', 'audiences', 'approach', 'values', 'founder', 'testimonials', 'markets', 'contact']) { if (k === 'testimonials' && !hasT) continue; const i = html.indexOf(norm(a[k].heading)); if (i <= last) { bad++; console.log(`FAIL order: ${k}`); } last = i; }
console.log(`${bad ? 'FAIL' : 'PASS'}: ${out.length} approved strings checked, ${bad} problem(s); testimonials section ${hasT ? 'shown' : 'hidden (none supplied)'}`);
process.exit(bad ? 1 : 0);
