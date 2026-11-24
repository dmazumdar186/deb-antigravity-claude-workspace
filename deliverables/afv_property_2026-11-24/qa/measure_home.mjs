// Home page transfer budget (desktop 1440, full scroll): node qa/measure_home.mjs <base>
import { chromium, GL_ARGS } from './pw.mjs';
const BASE = process.argv[2] || 'https://afv-property-services.pages.dev';
const b = await chromium.launch({ args: GL_ARGS }); const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
const rows = []; p.on('requestfinished', async (rq) => { try { const z = await rq.sizes(); rows.push([rq.url(), z.responseBodySize + z.responseHeadersSize]); } catch {} });
await p.goto(BASE + '/', { waitUntil: 'load' });
await p.waitForFunction(() => document.querySelector('[data-hero]').classList.contains('is-live'), null, { timeout: 60000 }).catch(() => {});
await p.evaluate(async () => { for (let y = 0; y < document.documentElement.scrollHeight; y += 600) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 120)); } });
await p.waitForTimeout(2500); await b.close();
const sum = (f) => rows.filter(([u]) => f(u)).reduce((a, [, n]) => a + n, 0);
const hero = (u) => /\/assets\/img\/(hero|gen)\//.test(u);
const out = { requests: rows.length, total_kb: Math.round(sum(() => true) / 1024), hero_and_photo_kb: Math.round(sum(hero) / 1024), rest_kb: Math.round(sum((u) => !hero(u)) / 1024), three_js_kb: Math.round(sum((u) => /three/.test(u)) / 1024), fonts_kb: Math.round(sum((u) => /fonts\.g/.test(u)) / 1024), pass: sum((u) => !hero(u)) < 1.2 * 1024 * 1024, top: rows.sort((a, b) => b[1] - a[1]).slice(0, 8).map(([u, n]) => [u.replace(BASE, ''), Math.round(n / 1024) + ' KB']) };
console.log(JSON.stringify(out, null, 1));
