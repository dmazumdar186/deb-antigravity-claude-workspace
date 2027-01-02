#!/usr/bin/env node
// AFV "wow" round: load performance (long tasks, CLS, LCP, transfer) + motion captures for the eye review.
// usage: node qa/wow.mjs --base http://127.0.0.1:8791 [--screens qa/screens/wow] [--json qa/results_wow_local.json]
// Read-only (no form posts). Captures: hero at load and +2 s, home at 4 scroll positions (incl. mid-animation), how it works
// mid-sequence, map with corridors drawn, a row hover with the light, the index photo following the cursor, a lead page,
// and a page transition mid-frame. wow2: every still waits for its animations to finish, except the transition shot.
import { chromium, devices, LAUNCH_OPTS } from './pw.mjs';
import { mkdirSync, writeFileSync } from 'node:fs';
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > -1 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8791').replace(/\/$/, '');
const SHOTS = arg('--screens', null); if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const JSON_OUT = arg('--json', null);
const results = []; let fails = 0;
const check = (name, ok, detail = '') => { results.push({ name, ok: !!ok, detail }); if (!ok) fails++; console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' :: ' + detail : ''}`); };
const IGNORE = /cloudflareinsights|favicon/;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await chromium.launch({ ...LAUNCH_OPTS, args: ['--autoplay-policy=no-user-gesture-required'] });
const CONFIGS = [
  { name: 'desktop', opts: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
  { name: 'iphone13', opts: { ...devices['iPhone 13'], deviceScaleFactor: 1 } }
];
const perfInit = () => {
  window.__perf = { long: [], cls: 0, lcp: null };
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__perf.long.push({ start: Math.round(e.startTime), dur: Math.round(e.duration) }); }).observe({ type: 'longtask', buffered: true }); } catch (e) {}
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__perf.cls += e.value; }).observe({ type: 'layout-shift', buffered: true }); } catch (e) {}
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (e.identifier === 'hero-poster' && !window.__perf.poster) { const r = e.intersectionRect; window.__perf.poster = { t: Math.round(e.startTime), cover: +(r.width * r.height / (innerWidth * innerHeight)).toFixed(2) }; } }).observe({ type: 'element', buffered: true }); } catch (e) {}
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__perf.lcp = { t: Math.round(e.startTime), tag: e.element && e.element.tagName, cls: e.element && e.element.className }; }).observe({ type: 'largest-contentful-paint', buffered: true }); } catch (e) {}
};
const shot = async (p, name) => { if (SHOTS) await p.screenshot({ path: `${SHOTS}/${name}.png` }); };
const out = {};
for (const c of CONFIGS) {
  const ctx = await browser.newContext(c.opts);
  const p = await ctx.newPage(); const errs = [];
  p.on('pageerror', (e) => errs.push(e.message));
  // the Cloudflare Web Analytics beacon cannot post from 127.0.0.1 (CORS); same allowance as qa/functional.mjs
  p.on('console', (m) => { const t = m.text(); if (m.type() !== 'error' || IGNORE.test(t)) return; const src = m.location().url || ''; /* the message names its resource; requestfailed can arrive later */ if (/^Failed to load resource: net::ERR_FAILED/.test(t) && /^https:\/\/([a-z]+\.)?cloudflareinsights\.com\//.test(src)) return; errs.push(`${t} ${src}`); });
  await p.addInitScript(perfInit);
  let bytes = 0, video = 0; const big = [];
  p.on('requestfinished', async (rq) => { try { const z = await rq.sizes(); const n = z.responseBodySize + z.responseHeadersSize; if (/\/assets\/video\//.test(rq.url())) video += n; else bytes += n; if (n > 60000) big.push([rq.url().replace(BASE, '').slice(0, 70), n]); } catch {} });
  await p.goto(BASE + '/?track=0', { waitUntil: 'load' });
  await sleep(900);
  const heroOp = await p.evaluate(() => ['.hero__sub', '.hero__actions', '.hero__title .ln > span'].map((q) => +getComputedStyle(document.querySelector(q)).opacity));
  check(`${c.name}: hero subline, buttons and headline fully visible 900 ms after load`, heroOp.every((o) => o === 1), heroOp.join(','));
  await shot(p, `${c.name}_01_hero-load`);
  await sleep(1350); await shot(p, `${c.name}_02_hero-plus2s`);
  await p.waitForFunction(() => window.__afvLenis && window.ScrollTrigger, null, { timeout: 20000 }).catch(() => {});
  await sleep(1500);
  const perf = await p.evaluate(() => window.__perf);
  const longMax = perf.long.reduce((m, t) => Math.max(m, t.dur), 0);
  // Chromium drops the poster's LCP entry in about 2% of loads although element timing shows it painted (120 of 120 loads, 2027-01-02).
  // So: the LCP entry names the poster, or the poster was painted over most of the screen no later than a film entry. Either way within 2.5 s.
  const isPoster = perf.lcp && perf.lcp.tag === 'IMG' && /hero__poster/.test(perf.lcp.cls), pp = perf.poster;
  const posterFirst = pp && pp.cover >= 0.5 && perf.lcp && (perf.lcp.tag === 'VIDEO' ? pp.t <= perf.lcp.t : perf.lcp.t <= pp.t);
  check(`${c.name}: hero poster is the first large paint, before the film`, !!(pp && pp.t <= 2500 && (isPoster || posterFirst)), JSON.stringify({ lcp: perf.lcp, poster: pp }));
  check(`${c.name}: long tasks on load (max ${longMax} ms)${c.name === 'desktop' ? ' none > 200 ms' : ''}`, c.name !== 'desktop' || longMax <= 200, JSON.stringify(perf.long));
  // scroll positions (desktop through Lenis with the wheel, phone with native scroll), captured once the reveals have finished
  const H = await p.evaluate(() => document.documentElement.scrollHeight - innerHeight);
  const marks = [0.16, 0.38, 0.6, 0.84];
  for (let i = 0; i < marks.length; i++) {
    const target = Math.round(H * marks[i]);
    if (c.name === 'desktop') { await p.mouse.move(700, 450); const cur = await p.evaluate(() => scrollY); await p.mouse.wheel(0, target - cur); await sleep(2400); }
    else { await p.evaluate((y) => scrollTo(0, y), target); await sleep(2000); }
    await shot(p, `${c.name}_0${3 + i}_scroll-${Math.round(marks[i] * 100)}pct`);
  }
  // how it works mid-sequence
  await p.evaluate(async () => { const s = document.querySelector('[data-how]'); const st = window.ScrollTrigger && window.ScrollTrigger.getAll().find((t) => t.trigger === s && t.pin); const y = st ? st.start + (st.end - st.start) * 0.55 : s.getBoundingClientRect().top + scrollY - innerHeight * 0.05; if (window.__afvLenis) window.__afvLenis.scrollTo(y, { immediate: true }); else scrollTo(0, y); });
  await sleep(1600);
  check(`${c.name}: step numbers are final (1,2,3), never 00`, await p.evaluate(() => [...document.querySelectorAll('.steps__n')].map((n) => n.getAttribute('data-n') + (getComputedStyle(n, '::before').content === `"${n.getAttribute('data-n')}"` ? '' : '!')).join(',')) === '1,2,3');
  await shot(p, `${c.name}_07_how-mid`);
  // map with corridors drawn
  await p.evaluate(() => { const m = document.querySelector('[data-map]'); const y = m.getBoundingClientRect().top + scrollY - (innerWidth > 800 ? 90 : 70); if (window.__afvLenis) window.__afvLenis.scrollTo(y, { immediate: true }); else scrollTo(0, y); });
  await sleep(2200);
  if (c.name === 'desktop') { const pt = await p.$('[data-pt][href="/areas/sellafield"] .pt__hit'); if (pt) { await pt.hover(); await sleep(400); } }
  await shot(p, `${c.name}_08_map-drawn`);
  // row hover with the gold light, then the index photo following the cursor (desktop)
  if (c.name === 'desktop') {
    await p.evaluate(() => { const t = document.querySelector('.strip'); window.__afvLenis.scrollTo(t.getBoundingClientRect().top + scrollY - 240, { immediate: true }); });
    await sleep(2000);
    const tile = await p.$('.strip .strip__item:nth-child(2)'); const b = await tile.boundingBox();
    await p.mouse.move(b.x + b.width * 0.45, b.y + b.height * 0.4, { steps: 8 }); await sleep(700);
    const glow = await p.evaluate(() => { const it = document.querySelector('.strip .strip__item:nth-child(2)'); const a = getComputedStyle(it, '::after'); return a.content === 'none' || a.content === 'normal' || +a.opacity === 0; });
    check('desktop: no glow on a hovered guide (photo eases in only)', glow);
    await p.mouse.move(5, 5);
    await p.evaluate(() => { const t = document.querySelector('[data-index]'); window.__afvLenis.scrollTo(t.getBoundingClientRect().top + scrollY - 260, { immediate: true }); });
    await sleep(1800);
    const row = await p.$('[data-index] li:nth-child(2) .index__row'); const rb = await row.boundingBox();
    await p.mouse.move(rb.x + rb.width * 0.25, rb.y + rb.height / 2, { steps: 6 }); await p.mouse.move(rb.x + rb.width * 0.36, rb.y + rb.height / 2 - 6, { steps: 10 }); await sleep(800);
    await shot(p, `${c.name}_09b_index-hover-photo`);
    // the feature-row photo light (gold radial, ~12%) for the hover-light still
    await p.mouse.move(5, 5);
    await p.evaluate(() => { const t = document.querySelector('.feat--1'); window.__afvLenis.scrollTo(t.getBoundingClientRect().top + scrollY - 140, { immediate: true }); });
    await sleep(1600);
    const fb = await (await p.$('.feat--1 .feat__ph')).boundingBox();
    await p.mouse.move(fb.x + fb.width * 0.55, fb.y + fb.height * 0.4, { steps: 8 }); await sleep(700);
    check('desktop: hover light shows on a feature photo (gold radial at 12%)', await p.evaluate(() => +getComputedStyle(document.querySelector('.feat--1 .feat__ph'), '::after').opacity) === 1);
    await shot(p, `${c.name}_09_tile-hover-light`);
    await p.mouse.move(5, 5); await sleep(400);
  }
  // full scroll for CLS + transfer, then totals
  await p.evaluate(async () => { for (let y = 0; y < document.documentElement.scrollHeight; y += 600) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); } });
  await sleep(1200);
  const end = await p.evaluate(() => ({ cls: window.__perf.cls, playing: document.querySelector('[data-hero]').classList.contains('is-playing') }));
  check(`${c.name}: CLS <= 0.05 (load + full scroll)`, end.cls <= 0.05, end.cls.toFixed(4));
  check(`${c.name}: hero video played`, end.playing);
  check(`${c.name}: home transfer <= 1.5 MB excluding the hero video`, bytes <= 1.5e6, `${(bytes / 1024).toFixed(0)} KB + video ${(video / 1024).toFixed(0)} KB`);
  check(`${c.name}: 0 console/page errors on home`, !errs.length, errs.slice(0, 2).join(' | '));
  out[c.name] = { longTasks: perf.long, longMax, lcp: perf.lcp, cls: +end.cls.toFixed(4), bytesExVideo: bytes, videoBytes: video, big };
  // lead page + a page transition mid-frame
  await p.goto(BASE + '/sell-a-home?track=0', { waitUntil: 'load' }); await sleep(900); await shot(p, `${c.name}_10_lead-page`);
  let tp = p, tctx = null;
  if (c.name !== 'desktop') { tctx = await browser.newContext(devices['iPhone 13']); tp = await tctx.newPage(); }
  { const p = tp;
  await p.goto(BASE + '/about?track=0', { waitUntil: 'load' }); await sleep(800);
  const link = c.name === 'desktop' ? '.nav a[href="/areas"]' : '.ftr a[href="/contact"]';
  if (c.name !== 'desktop') await p.evaluate(() => scrollTo(0, document.body.scrollHeight));
  await sleep(300);
  await Promise.all([p.click(link, { noWaitAfter: true }), (async () => { await sleep(110); await shot(p, `${c.name}_11_page-transition-mid`); })()]);
  await p.waitForLoadState('load'); await sleep(300);
  }
  if (c.name === 'desktop') {
    // /about after a mouse click from /areas, once the transition has settled (only About may look current)
    await p.click('.nav a[href="/about"]'); await p.waitForLoadState('load'); await sleep(1400);
    const cur = await p.evaluate(() => [...document.querySelectorAll('.nav a')].filter((a) => getComputedStyle(a).backgroundColor !== 'rgba(0, 0, 0, 0)').map((a) => a.getAttribute('href')));
    check('desktop: /about after the transition shows only About as current', cur.length === 1 && cur[0] === '/about', JSON.stringify(cur));
    await shot(p, `${c.name}_12_about-settled`);
  }
  if (tctx) await tctx.close();
  await ctx.close();
}
await browser.close();
if (JSON_OUT) writeFileSync(JSON_OUT, JSON.stringify({ at: new Date().toISOString(), base: BASE, fails, results, perf: out }, null, 1));
console.log(`\n${results.length - fails}/${results.length} passed`);
process.exit(fails ? 1 : 0);
