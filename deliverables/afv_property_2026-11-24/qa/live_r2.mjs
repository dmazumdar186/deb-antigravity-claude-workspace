#!/usr/bin/env node
// Live read-only check after the fix-round-1 deploy: console errors per device, Turnstile widget, screenshots to qa/screens_r2/.
// usage: node qa/live_r2.mjs [--base https://afv-property-services.pages.dev]
import { chromium, devices, GL_ARGS, LAUNCH_OPTS } from './pw.mjs';
import { mkdirSync, writeFileSync } from 'node:fs';
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > -1 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'https://afv-property-services.pages.dev');
const NOSHOTS = process.argv.includes('--noshots');
const OUT = new URL('./screens_r2/', import.meta.url).pathname; mkdirSync(OUT, { recursive: true });
const sm = await (await fetch(`${BASE}/sitemap.xml`)).text();
const ALL = [...new Set([...[...sm.matchAll(/<loc>https?:\/\/[^/]+(\/[^<]*)<\/loc>/g)].map((m) => m[1]), '/property-wholesaling', '/rentals', '/complaints'])];
const LEAD = ['/first-time-buyers', '/buy-a-home', '/sell-a-home', '/property-wholesaling', '/facing-repossession', '/rentals'];
const KEY = ['/', '/sell-a-home', '/facing-repossession', '/contact', '/homes-for-sale', '/areas/leiston', '/blog/first-time-buyer-checklist', '/about'];
const FULL = ['/', '/sell-a-home', '/facing-repossession'];
const CTX = [
  { name: 'desktop', opts: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }, pages: ALL },
  { name: 'iphone13', opts: { ...devices['iPhone 13'], deviceScaleFactor: 1 }, pages: [...new Set([...KEY, ...LEAD])] },
  { name: 'pixel7', opts: { ...devices['Pixel 7'], deviceScaleFactor: 1 }, pages: [...new Set([...KEY, ...LEAD])] },
  { name: 'reduced', opts: { ...devices['Pixel 7'], deviceScaleFactor: 1, reducedMotion: 'reduce' }, pages: KEY }
];
const res = { base: BASE, when: new Date().toISOString(), devices: {}, turnstile: null, shots: 0 };
const b = await chromium.launch({ args: GL_ARGS, ...LAUNCH_OPTS });
for (const c of CTX) {
  const ctx = await b.newContext({ ...c.opts, ignoreHTTPSErrors: true }); const errs = [], tp = [];
  for (const path of c.pages) {
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errs.push(`${path}: ${e.message}`));
    p.on('console', (m) => { if (m.type() !== 'error') return; const u = (m.location() && m.location().url) || ''; const own = !/challenges\.cloudflare\.com/.test(u); (own ? errs : tp).push(`${path}: ${m.text().slice(0, 160)} @ ${u.slice(0, 80)}`); });
    await p.goto(BASE + path + (path.includes('?') ? '&' : '?') + 'track=0', { waitUntil: 'load' });
    await p.waitForTimeout(path === '/' ? 2500 : 1200);
    const tag = `${c.name}${path.replace(/\//g, '_')}`;
    if (!NOSHOTS) await p.screenshot({ path: `${OUT}${tag}-top.png` }); res.shots++;
    if (!NOSHOTS && FULL.includes(path) && (c.name === 'desktop' || c.name === 'pixel7')) { if (!NOSHOTS) await p.screenshot({ path: `${OUT}${tag}-full.png`, fullPage: true }); res.shots++; }
    if (c.name === 'desktop' && path === '/contact') res.turnstile = await p.waitForFunction(() => { const i = document.querySelector('[name="cf-turnstile-response"]'); return (i && i.value) || document.querySelector('[data-turnstile] iframe, [data-turnstile] > div'); }, null, { timeout: 20000 }).then(() => true).catch(() => false);
    if (path === '/' && c.name !== 'reduced') {
      await p.waitForFunction(() => document.querySelector('[data-hero]').classList.contains('is-live'), null, { timeout: 60000 }).catch(() => {});
      for (const f of c.name === 'desktop' ? [0, 0.3, 0.55, 0.95] : [0.5]) {
        await p.evaluate((f) => { const h = document.querySelector('[data-hero]'); scrollTo(0, h.offsetTop + (h.offsetHeight - innerHeight) * f); }, f);
        await p.waitForTimeout(1500); if (!NOSHOTS) await p.screenshot({ path: `${OUT}${c.name}_hero-${f}.png` }); res.shots++;
      }
    }
    await p.close();
  }
  res.devices[c.name] = { pages: c.pages.length, console_errors_site: errs.length, console_errors_turnstile_iframe: tp.length, sample: errs.slice(0, 5) };
  console.log(c.name, c.pages.length, 'pages,', errs.length, 'site console errors,', tp.length, 'inside the Turnstile iframe |', errs.slice(0, 3).join(' | '));
  await ctx.close();
}
await b.close();
console.log('turnstile widget:', res.turnstile, 'shots:', res.shots);
writeFileSync(new URL('./results_live_r2.json', import.meta.url), JSON.stringify(res, null, 1));
