#!/usr/bin/env node
// AFV functional + site-check + a11y + budget suite.
// usage: node qa/functional.mjs --base http://127.0.0.1:8788 [--forms] [--screens qa/screens] [--json qa/results.json]
// --forms submits test enquiries (use on local `wrangler pages dev`; live uses qa/e2e_live.mjs, one row only).
import { chromium, devices, GL_ARGS, axePath, LAUNCH_OPTS } from './pw.mjs';
import { mkdirSync, writeFileSync } from 'node:fs';
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > -1 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8788').replace(/\/$/, '');
const FORMS = process.argv.includes('--forms');
// --part desktop|iphone13|pixel7|reduced|columns runs one slice, so local_all.mjs can run them side by side; default = everything
const PART = arg('--part', 'all'), part = (n) => PART === 'all' || PART === n;
const SHOTS = arg('--screens', null); if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const results = []; let fails = 0;
const check = (name, ok, detail = '') => { results.push({ name, ok: !!ok, detail }); if (!ok) fails++; console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' :: ' + detail : ''}`); };
// Cloudflare's edge refuses its own Turnstile frame now and then (403, 2 of 120 loads measured from CI on 2026-12-29). That error is excused only
// when a 403 from challenges.cloudflare.com was seen on that page, and each one is printed. Everything else still fails.
const watch403 = (p) => { const w = { n: 0 }; p.on('response', (r) => { if (r.status() === 403 && new URL(r.url()).host === 'challenges.cloudflare.com') w.n++; }); return w; };
const excuse403 = (errs, w, where) => { // one refusal logs two lines (the status, then the browser refusing to show the error page): each kind is excused at most once per 403
  const kinds = [/status of 403 \(\) chrome-error:\/\/chromewebdata\/$/, /^Refused to display 'https:\/\/challenges\.cloudflare\.com\/' in a frame because it set 'X-Frame-Options'/].map((re) => ({ re, left: w.n }));
  return errs.filter((e) => { const k = kinds.find((x) => x.left > 0 && x.re.test(e)); if (k) { k.left--; console.log(`   note ${where}: Cloudflare refused its own Turnstile frame (403)`); } return !k; }); };
const IGNORE = /ERR_CERT|net::ERR_CONNECTION|cloudflareinsights|favicon/;
const DUMMY = 'XXXX.DUMMY.TOKEN.XXXX'; // Turnstile test token, accepted by the always-pass test secret

const sm = await (await fetch(`${BASE}/sitemap.xml`)).text();
const PATHS = [...sm.matchAll(/<loc>[^<]*?\.dev(\/[^<]*)<\/loc>|<loc>https?:\/\/[^/]+(\/[^<]*)<\/loc>/g)].map((m) => m[1] || m[2]);
check('sitemap lists pages', PATHS.length >= 28, `${PATHS.length} urls`);
check('regulated pages kept out of the sitemap', !PATHS.includes('/rentals') && !PATHS.includes('/property-wholesaling'));
for (const reg of ['/rentals', '/property-wholesaling', '/complaints']) { const r = await fetch(BASE + reg); check(`${reg} reachable (200)`, r.status === 200, String(r.status)); }
const rb = await (await fetch(`${BASE}/robots.txt`)).text();
check('pre-launch robots.txt disallows all', /Disallow: \/\s*$/m.test(rb) && !/Allow: \//.test(rb));

// ---- HTTP layer
for (const p of PATHS) { const r = await fetch(BASE + p, { redirect: 'manual' }); if (r.status !== 200) check(`HTTP 200 ${p}`, false, String(r.status)); }
check('every sitemap page HTTP 200', !results.some((r) => r.name.startsWith('HTTP 200') && !r.ok), `${PATHS.length} pages`);
const nf = await fetch(`${BASE}/this-page-does-not-exist`); const nfb = await nf.text();
check('unknown URL returns 404 page', nf.status === 404 && /could not find that page/.test(nfb), String(nf.status));
const rd = await fetch(`${BASE}/home`, { redirect: 'manual' }); check('_redirects /home -> /', [301, 308].includes(rd.status), `${rd.status} ${rd.headers.get('location')}`);
const hh = await fetch(`${BASE}/`); const csp = hh.headers.get('content-security-policy') || '';
check('CSP header on pages', /default-src 'self'/.test(csp) && /frame-ancestors 'none'/.test(csp));
check('nosniff + referrer-policy headers', hh.headers.get('x-content-type-options') === 'nosniff' && !!hh.headers.get('referrer-policy'));
check('pre-launch X-Robots-Tag noindex, nofollow', /noindex, nofollow/.test(hh.headers.get('x-robots-tag') || ''));
check('CSP has no Google Fonts origins', !/fonts\.g/.test(csp));
{ const w = await fetch(`${BASE}/assets/guides/property-wholesaling-guide.pdf`, { redirect: 'manual' }); check('withdrawn wholesaling guide PDF 301 -> /property-wholesaling', w.status === 301 && /\/property-wholesaling$/.test(w.headers.get('location') || ''), `${w.status} ${w.headers.get('location')}`); }
{ const linked = []; for (const p of [...PATHS, '/rentals', '/property-wholesaling']) { const h = await (await fetch(BASE + p)).text(); if (/<a\b[^>]*\bhref="(?:https?:\/\/[^"/]+)?\/(?:rentals|property-wholesaling|wholesaling)(?:[?#][^"]*)?"/.test(h)) linked.push(p); } check('no page links to the held regulated pages', !linked.length, linked.join(' ')); }
{ const h = await (await fetch(`${BASE}/contact`)).text(); check('contact form offers all 9 enquiry categories', ['buying', 'selling', 'rentals', 'wholesaling', 'investing', 'repossession', 'contractor', 'estate-agent', 'professional'].every((v) => h.includes(`<option value="${v}">`))); }
{ const r = await (await fetch(`${BASE}/facing-repossession`)).text(), s2 = await (await fetch(`${BASE}/sell-a-home`)).text(); check('repossession page has no marketing opt-in (sell-a-home keeps it)', !/followup_consent/.test(r) && /followup_consent/.test(s2)); }
for (const g of ['first-time-buyer-checklist', 'selling-your-home-guide', 'repossession-free-help-guide']) {
  const r = await fetch(`${BASE}/assets/guides/${g}.pdf`); const buf = Buffer.from(await r.arrayBuffer());
  check(`guide ${g}.pdf downloads`, r.status === 200 && buf.slice(0, 4).toString() === '%PDF', `${r.status} ${buf.length}B`);
}
for (const f of ['robots.txt', 'sitemap.xml', 'manifest.webmanifest', 'favicon.ico', 'assets/img/og.jpg', 'admin/config.yml']) { const r = await fetch(`${BASE}/${f}`); check(`asset /${f}`, r.status === 200, String(r.status)); }
// ---- cache policy: content-hashed asset URLs (build.mjs hashAssets) + _headers
{
  const html = await (await fetch(`${BASE}/`)).text();
  check('HTML Cache-Control: no-cache', /no-cache/.test((await fetch(`${BASE}/about`)).headers.get('cache-control') || ''));
  const urls = [...new Set([...html.matchAll(/\/assets\/[A-Za-z0-9_\-\/.]+\.[a-z0-9]+(\?v=[^"'\s,)]*)?/g)].map((m) => m[0]))];
  check('every asset URL on / carries a 10-hex content hash', urls.length > 10 && urls.every((u) => /\?v=[0-9a-f]{10}$/.test(u)), `${urls.length} urls; bad: ${urls.filter((u) => !/\?v=[0-9a-f]{10}$/.test(u)).slice(0, 3).join(' ')}`);
  const css = urls.find((u) => u.startsWith('/assets/css/site.css')), js = urls.find((u) => u.startsWith('/assets/js/main.js'));
  const cr = await fetch(BASE + css); const cc = cr.headers.get('cache-control') || '';
  check('hashed CSS: public, max-age=31536000, immutable (no duplicate header)', cc === 'public, max-age=31536000, immutable', cc);
  const mainSrc = await (await fetch(BASE + js)).text();
  check('main.js has no 3D scene import (three.js hero removed)', !/hero\.js|three/.test(mainSrc));
  check('main.js has no frame-sequence hero code (canvas film removed)', !/createImageBitmap|hero-film|makeFilm/.test(mainSrc) && !/id="hero-film"|hero__canvas/.test(html));
  const vids = ['d-webm', 'd-mp4', 'm-webm', 'm-mp4'].map((k) => [k, (html.match(new RegExp(`data-${k}="([^"]+)"`)) || [])[1]]);
  check('hero video wired: 4 data sources (16:9 + 9:16, webm + mp4), hashed', vids.every(([, u]) => u && /\?v=[0-9a-f]{10}$/.test(u)), JSON.stringify(vids.map(([k, u]) => k + ':' + !!u)));
  for (const [k, u] of vids) if (u) { const r = await fetch(BASE + u); const n = (await r.arrayBuffer()).byteLength; const cap = k.startsWith('d') ? 2.5e6 : 1.2e6; check(`hero ${k} <= ${cap / 1e6} MB, video type`, r.ok && n <= cap && /video\//.test(r.headers.get('content-type') || ''), `${n} B ${r.headers.get('content-type')}`); }
  check('hero video: muted loop playsinline, no autoplay src (set after load)', /<video class="hero__video" muted loop playsinline preload="none"/.test(html) && !/<video class="hero__video"[^>]*\ssrc=/.test(html));
  check('hero poster: graded keyframe, 16:9 + 9:16, fetchpriority high', /<source media="\(max-width: 800px\)" srcset="\/assets\/img\/hero\/poster-m\.webp\?v=/.test(html) && /class="hero__poster" src="\/assets\/img\/hero\/poster-d\.webp\?v=[0-9a-f]{10}"[^>]*fetchpriority="high"/.test(html));
  check('hero: headline, subline and "Request a callback" in the HTML', /<h1 class="hero__title">[\s\S]*Better homes,[\s\S]*better value\.<\/span><\/span><\/h1>/.test(html) && /class="hero__sub"/.test(html) && /hero__actions[^>]*><a class="btn btn--gold[^"]*" href="\/contact"[^>]*>Request a callback</.test(html));
  const csp2 = (await fetch(`${BASE}/`)).headers.get('content-security-policy') || '';
  check('CSP allows the pinned motion libraries (cdnjs + jsDelivr) and nothing broader', /script-src 'self' https:\/\/cdnjs\.cloudflare\.com https:\/\/cdn\.jsdelivr\.net /.test(csp2) && !/script-src[^;]*\*/.test(csp2));
  check('motion libs pinned with SRI (gsap 3.12.5, ScrollTrigger 3.12.5, lenis 1.1.13)', /gsap\/3\.12\.5\/gsap\.min\.js', 'sha384-/.test(mainSrc) && /gsap\/3\.12\.5\/ScrollTrigger\.min\.js', 'sha384-/.test(mainSrc) && /lenis@1\.1\.13\/dist\/lenis\.min\.js', 'sha384-/.test(mainSrc));
}
const api = (p, body) => fetch(BASE + p, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).then(async (r) => ({ s: r.status, j: await r.json().catch(() => ({})) }));
check('GET /api/enquiry is 405', (await fetch(`${BASE}/api/enquiry`)).status === 405);
check('enquiry rejects bad email (422)', (await api('/api/enquiry', { name: 'QA', email: 'nope', category: 'selling', page: '/qa' })).s === 422);
check('enquiry rejects unknown category (422)', (await api('/api/enquiry', { name: 'QA', email: 'qa@example.com', category: 'mortgages', page: '/qa' })).s === 422);
const hp = await api('/api/enquiry', { name: 'Bot', email: 'bot@example.com', category: 'selling', page: '/qa', website: 'http://spam' });
check('honeypot answers ok without saving', hp.s === 200 && hp.j.id === 0);
check('callback rejects bad token (403)', (await api('/api/callback', { id: 1, token: 'x', phone: '07700900000' })).s === 403);
check('event endpoint allow-list (page_view, form_start)', [200, 202].includes((await api('/api/event', { name: 'page_view', page: '/qa' })).s) && [200, 202].includes((await api('/api/event', { name: 'form_start', page: '/qa' })).s) && (await api('/api/event', { name: 'hack', page: '/qa' })).s === 422);
if (FORMS && part('desktop')) {
  const body = { name: 'TEST — ProdCraft QA', email: `qa+${Date.now()}@prodcraft.fyi`, category: 'selling', page: '/qa-idem', message: 'Automated QA', session_key: `fn-${Date.now()}`, turnstile: DUMMY };
  const a = await api('/api/enquiry', body), b = await api('/api/enquiry', body);
  check('duplicate submit (same session_key) returns same id', a.j.ok && b.j.ok && a.j.id === b.j.id && b.j.duplicate === true, `${a.j.id} / ${b.j.id}`);
  const c1 = await api('/api/callback', { id: a.j.id, token: a.j.token, phone: '07700 900123', best_time: 'Any time' });
  const c2 = await api('/api/callback', { id: a.j.id, token: a.j.token, phone: '07700 900123', best_time: 'Any time' });
  check('callback saves, repeat is idempotent', c1.j.ok && c2.j.duplicate === true);
  check('callback rejects bad phone (422)', (await api('/api/callback', { id: a.j.id, token: a.j.token, phone: '12' })).s === 422);
}

// ---- browser layer
const browser = await chromium.launch({ args: GL_ARGS, ...LAUNCH_OPTS });
const AXE = axePath();
const CTX = [
  { name: 'desktop', opts: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
  { name: 'iphone13', opts: { ...devices['iPhone 13'], deviceScaleFactor: 1 } },
  { name: 'pixel7', opts: { ...devices['Pixel 7'], deviceScaleFactor: 1 } },
  { name: 'reduced', opts: { ...devices['Pixel 7'], deviceScaleFactor: 1, reducedMotion: 'reduce' } }
];
const KEY = ['/', '/sell-a-home', '/facing-repossession', '/contact', '/homes-for-sale', '/areas/leiston', '/blog/first-time-buyer-checklist', '/about'];
for (const c of CTX.filter((x) => part(x.name))) {
  const ctx = await browser.newContext({ ...c.opts, bypassCSP: false, ignoreHTTPSErrors: true });
  let thirdFont = 0; ctx.on('request', (rq) => { if (/fonts\.(googleapis|gstatic)\.com/.test(rq.url())) thirdFont++; });
  const pages = c.name === 'desktop' ? PATHS : KEY;
  let consoleBad = 0, overflowBad = [], tapBad = [], inputBad = [], cspBad = 0;
  for (const path of pages) {
    const p = await ctx.newPage(); let errs = []; const w403 = watch403(p);
    p.on('pageerror', (e) => errs.push(e.message));
    p.on('console', (m) => { const t = m.text(); if (/Content Security Policy/i.test(t)) cspBad++; if (m.type() !== 'error' || IGNORE.test(t)) return; const src = m.location().url || ''; /* the message names its resource; requestfailed can arrive later */ if (/^Failed to load resource: net::ERR_FAILED/.test(t) && /^https:\/\/([a-z]+\.)?cloudflareinsights\.com\//.test(src)) return; errs.push(`${t} ${src}`); });
    const r = await p.goto(BASE + path + (path.includes('?') ? '&' : '?') + 'track=0', { waitUntil: 'load' });
    const vis = await p.evaluate(() => { const t = document.body.innerText; const m = /\[[A-Z][^\]\n]{3,}\]|to be confirmed/i.exec(t); const metaR = document.querySelector('meta[name=robots]'); return { ph: m && m[0], robots: metaR && metaR.content, complaints: !!document.querySelector('footer a[href="/complaints"]') }; });
    if (vis.ph) check(`${c.name} ${path} no visible placeholder`, false, vis.ph);
    if (c.name === 'desktop' && (!vis.robots || !/noindex/.test(vis.robots))) check(`${path} meta robots noindex`, false, String(vis.robots));
    if (c.name === 'desktop' && !vis.complaints) check(`${path} footer links /complaints`, false);
    if (!r || r.status() !== 200) { check(`${c.name} ${path} loads`, false, String(r && r.status())); await p.close(); continue; }
    await p.waitForTimeout(path === '/' ? 1500 : 400);
    // fling + walk (site_check)
    await p.evaluate(() => { document.documentElement.style.scrollBehavior = 'auto'; scrollTo(0, 2600); });
    await p.waitForTimeout(150);
    const hidden = await p.evaluate(() => [...document.querySelectorAll('.reveal')].filter((e) => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight && r.height > 0 && getComputedStyle(e).opacity === '0'; }).length);
    if (hidden && c.name !== 'desktop') check(`${c.name} ${path} nothing hidden after fling`, false, `${hidden}`);
    const m = await p.evaluate((mobile) => {
      const out = { overflow: document.documentElement.scrollWidth - innerWidth, taps: [], inputs: [] };
      if (mobile) {
        for (const el of document.querySelectorAll('a,button,input,select,textarea')) { let r = el.getBoundingClientRect(); if (el.type === 'checkbox' && el.labels && el.labels[0]) { const l = el.labels[0].getBoundingClientRect(); r = { width: r.width + l.width, height: Math.max(r.height, l.height) }; } /* a checkbox's target includes its label */ const cs = getComputedStyle(el); if (cs.display === 'inline' || el.closest('.prose,p,li,figcaption,.crumbs,footer,.hp,.links,.regions')) continue; if (r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && (r.height < 40 || r.width < 40)) out.taps.push(`${el.tagName}.${el.className} ${Math.round(r.width)}x${Math.round(r.height)}`); }
        for (const el of document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select,textarea')) { if (el.closest('.hp')) continue; if (parseFloat(getComputedStyle(el).fontSize) < 16) out.inputs.push(el.id); }
      }
      return out;
    }, c.name !== 'desktop');
    if (m.overflow > 0) overflowBad.push(`${path} ${m.overflow}px`);
    if (m.taps.length) tapBad.push(`${path}: ${m.taps.slice(0, 3).join(', ')}`);
    if (m.inputs.length) inputBad.push(`${path}: ${m.inputs.join(',')}`);
    errs = excuse403(errs, w403, `${c.name} ${path}`);
    if (errs.length) { consoleBad++; console.log(`   console ${c.name} ${path}: ${errs[0].slice(0, 260)}`); }
    // axe (desktop + iphone, key pages)
    if (AXE && KEY.includes(path) && (c.name === 'desktop' || c.name === 'iphone13')) {
      const ax = await browser.newContext({ ...c.opts, bypassCSP: true }); const ap = await ax.newPage();
      await ap.goto(BASE + path + '?noscene=1', { waitUntil: 'load' }); await ap.waitForTimeout(3000); await ap.addScriptTag({ path: AXE });
      const res = await ap.evaluate(async () => { const r = await window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }); return r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, t: v.nodes[0] && v.nodes[0].target.join(' ') })); });
      const serious = res.filter((v) => ['serious', 'critical'].includes(v.impact));
      check(`axe ${c.name} ${path}: no serious/critical`, !serious.length, serious.map((v) => `${v.id}(${v.n}) ${v.t}`).join('; ') || `${res.length} minor`);
      await ax.close();
    }
    if (SHOTS && (KEY.includes(path) || path.startsWith('/first') || path.startsWith('/rentals') || path.startsWith('/property') || path.startsWith('/buy'))) {
      await p.evaluate(() => scrollTo(0, 0)); await p.waitForTimeout(300);
      const tag = `${c.name}${path.replace(/\//g, '_')}`;
      await p.screenshot({ path: `${SHOTS}/${tag}-top.png` });
      if (c.name === 'desktop' || c.name === 'pixel7') await p.screenshot({ path: `${SHOTS}/${tag}-full.png`, fullPage: true });
    }
    await p.close();
  }
  check(`${c.name}: 0 console/page errors`, consoleBad === 0, `${consoleBad} page(s) with errors over ${pages.length}`);
  check(`${c.name}: no visible placeholders, meta noindex + complaints link on every page`, !results.some((x) => !x.ok && / (no visible placeholder|meta robots noindex|footer links \/complaints)$/.test(x.name)));
  check(`${c.name}: no Google Fonts requests (self-hosted)`, thirdFont === 0, String(thirdFont));
  check(`${c.name}: no CSP violations`, cspBad === 0, String(cspBad));
  check(`${c.name}: no horizontal overflow`, !overflowBad.length, overflowBad.join(' | '));
  if (c.name !== 'desktop') { check(`${c.name}: tap targets >= 40px`, !tapBad.length, tapBad.slice(0, 3).join(' | ')); check(`${c.name}: inputs >= 16px`, !inputBad.length, inputBad.join(' | ')); }

  // hero behaviour
  const p = await ctx.newPage(); const hErr = [];
  p.on('pageerror', (e) => hErr.push(e.message));
  const transfer = { total: 0, heroImg: 0, list: [] };
  const cdp = c.name === 'desktop' ? await ctx.newCDPSession(p) : null;
  if (cdp) p.on('requestfinished', async (rq) => { try { const z = await rq.sizes(); const n = z.responseBodySize + z.responseHeadersSize; const u = rq.url(); transfer.total += n; if (/\/assets\/img\/(hero|gen)\//.test(u)) transfer.heroImg += n; transfer.list.push([u.replace(BASE, ''), n]); } catch {} });
  await p.addInitScript(() => { window.__afvCls = 0; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__afvCls += e.value; }).observe({ type: 'layout-shift', buffered: true }); } catch (e) {} });
  await p.goto(BASE + '/?track=0', { waitUntil: 'load' });
  const lcp = await p.evaluate(() => new Promise((res) => { let last = null; new PerformanceObserver((l) => { for (const e of l.getEntries()) last = e; }).observe({ type: 'largest-contentful-paint', buffered: true }); setTimeout(() => res(last ? { tag: last.element && last.element.tagName, cls: last.element && last.element.className, size: last.size } : null), 2500); }));
  check(`${c.name}: LCP element is the hero poster image`, lcp && lcp.tag === 'IMG' && /hero__poster/.test(lcp.cls), JSON.stringify(lcp));
  const atLoad = await p.evaluate(() => { const h = document.querySelector('.hero__title'), r = h.getBoundingClientRect(), b = document.querySelector('.hero__actions .btn'); return { h1: r.height > 0 && r.top >= 0 && r.bottom <= innerHeight, cta: !!b && b.getBoundingClientRect().bottom <= innerHeight, over: document.querySelector('.hdr').classList.contains('is-over') }; });
  check(`${c.name}: headline, subline and callback button in the first viewport`, atLoad.h1 && atLoad.cta, JSON.stringify(atLoad));
  check(`${c.name}: header transparent over the hero at the top`, atLoad.over);
  if (c.name === 'reduced') {
    await p.waitForTimeout(2500);
    const st = await p.evaluate(() => { const v = document.querySelector('[data-hero-video]'); return { src: v ? v.currentSrc || v.getAttribute('src') || '' : 'none', video: v ? getComputedStyle(v).display : 'none', poster: getComputedStyle(document.querySelector('.hero__poster')).display !== 'none', motion: !!window.gsap || document.documentElement.classList.contains('is-motion') }; });
    check('reduced motion: poster only, no video loaded, no motion libraries', !st.src && st.video === 'none' && st.poster && !st.motion, JSON.stringify(st));
  } else {
    const playing = await p.waitForFunction(() => document.querySelector('[data-hero]').classList.contains('is-playing') && !document.querySelector('[data-hero-video]').paused, null, { timeout: 30000 }).then(() => true).catch(() => false);
    const vinfo = await p.evaluate(() => { const v = document.querySelector('[data-hero-video]'); return { src: (v.currentSrc || '').replace(/^.*\/assets/, '/assets'), w: v.videoWidth, h: v.videoHeight, loop: v.loop, muted: v.muted }; });
    check(`${c.name}: hero loop plays muted over the poster (${c.name === 'desktop' ? '16:9' : '9:16'} file)`, playing && vinfo.loop && vinfo.muted && (c.name === 'desktop' ? vinfo.w === 1600 : vinfo.h === 1280), JSON.stringify(vinfo));
    const motion = await p.waitForFunction(() => document.documentElement.classList.contains('is-motion') && window.ScrollTrigger && window.__afvLenis, null, { timeout: 20000 }).then(() => true).catch(() => false);
    check(`${c.name}: motion layer initialises (GSAP, ScrollTrigger, Lenis)`, motion);
    await p.evaluate(() => scrollTo(0, 600)); await p.waitForTimeout(400);
    check(`${c.name}: header turns solid after scrolling`, await p.evaluate(() => !document.querySelector('.hdr').classList.contains('is-over')));
    if (c.name !== 'desktop') {
      await p.evaluate(() => scrollTo(0, document.querySelector('#help').offsetTop + 400)); await p.waitForTimeout(500);
      check(`${c.name}: mobile callback bar appears after the hero`, await p.evaluate(() => document.querySelector('[data-mbar]').classList.contains('is-on')));
    }
    check(`${c.name}: step numbers start at their final values (never "00")`, await p.evaluate(() => [...document.querySelectorAll('.steps__n')].map((n) => n.getAttribute('data-n') + (getComputedStyle(n, '::before').content === `"${n.getAttribute('data-n')}"` ? '' : '!')).join(',')) === '1,2,3');
    const how = await p.evaluate(async () => { const s = document.querySelector('[data-how]'); const st = window.ScrollTrigger.getAll().find((t) => t.trigger === s && t.pin); const w = s.querySelector('.steps-wrap'); const y = st ? st.start + (st.end - st.start) * 0.95 : w.getBoundingClientRect().bottom + scrollY - innerHeight * 0.4; window.__afvLenis.scrollTo(y, { immediate: true }); await new Promise((r) => setTimeout(r, 1500)); return { pinned: !!st, dist: st ? Math.round(st.end - st.start) : 0, vh: innerHeight, on: document.querySelectorAll('[data-how] li.is-on').length, nums: [...document.querySelectorAll('.steps__n')].map((n) => n.getAttribute('data-n') + (getComputedStyle(n, '::before').content === `"${n.getAttribute('data-n')}"` ? '' : '!')).join(',') }; });
    check(`${c.name}: how it works plays (3 steps lit, numbers final 1,2,3)${c.name === 'desktop' ? ', pinned <= 1 viewport' : ', not pinned'}`, how.on === 3 && how.nums === '1,2,3' && (c.name === 'desktop' ? how.pinned && how.dist <= how.vh : !how.pinned), JSON.stringify(how));
    const map = await p.evaluate(async () => { const m = document.querySelector('[data-map]'); window.__afvLenis.scrollTo(m.getBoundingClientRect().top + scrollY - innerHeight * 0.1, { immediate: true }); await new Promise((r) => setTimeout(r, 2000)); return { pts: [...m.querySelectorAll('[data-pt]')].map((a) => a.getAttribute('href')).filter((h) => /^\/areas\/[a-z0-9-]+$/.test(h)).length, landed: [...m.querySelectorAll('.pt__dot')].every((d) => { const t = getComputedStyle(d).transform; return t === 'none' || /^matrix\(1, 0, 0, 1/.test(t); }), halos: [...m.querySelectorAll('[data-halo]')].filter((h) => +getComputedStyle(h).opacity > 0.99).length }; });
    check(`${c.name}: map shows 11 linked area points and the 4 region halos once it plays`, map.pts === 11 && map.landed && map.halos === 4, JSON.stringify(map));
  }
  const vitals = await p.evaluate(() => ({ cls: +(window.__afvCls || 0).toFixed(4) }));
  check(`${c.name}: CLS <= 0.05 over load and full scroll`, vitals.cls <= 0.05, JSON.stringify(vitals));
  if (cdp) {
    await p.evaluate(async () => { for (let y = 0; y < document.documentElement.scrollHeight; y += 700) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 80)); } }); await p.waitForTimeout(1200);
    const kb = (n) => (n / 1024).toFixed(0) + ' KB';
    // transfer budget: see qa/measure_home.mjs (qa/transfer_home_live.json)
  }
  check(`${c.name}: hero page no errors`, !hErr.length, hErr[0] || '');
  await p.close();

  // forms in the browser (two-step) on a lead page
  if (FORMS && c.name !== 'reduced') {
    const f = await ctx.newPage(); let fe = []; const f403 = watch403(f);
    f.on('pageerror', (e) => fe.push(e.message)); f.on('console', (m) => { const t = m.text(); if (m.type() !== 'error' || IGNORE.test(t)) return; const src = m.location().url || ''; /* the message names its resource; requestfailed can arrive later */ if (/^Failed to load resource: net::ERR_FAILED/.test(t) && /^https:\/\/([a-z]+\.)?cloudflareinsights\.com\//.test(src)) return; fe.push(`${t} ${src}`); });
    await f.goto(BASE + '/first-time-buyers?utm_source=qa&utm_medium=test&utm_campaign=functional', { waitUntil: 'load' });
    for (let i = 0, seen = 0; i < 2; i++) { await f.waitForTimeout(1500); if (f403.n === seen) break; seen = f403.n; await f.reload({ waitUntil: 'load' }); } // refused frame: load again, the form checks below stay strict
    await f.fill('#enquire-name', 'TEST — ProdCraft QA'); await f.fill('#enquire-email', `qa+${c.name}${Date.now()}@prodcraft.fyi`); await f.fill('#enquire-msg', 'Automated QA run');
    check(`${c.name}: follow-up consent box present and unticked`, (await f.$eval('#enquire-fu', (x) => x.type === 'checkbox' && !x.checked).catch(() => false)));
    await f.check('#enquire-fu');
    // Turnstile: when the build carries a sitekey, wait for the widget token (the test key needs challenges.cloudflare.com)
    if (await f.$('[data-form][data-sitekey]')) {
      const ts = await f.waitForFunction(() => { const i = document.querySelector('[name="cf-turnstile-response"]'); return i && i.value; }, null, { timeout: 30000 }).then(() => true).catch(() => false);
      check(`${c.name}: Turnstile widget renders and issues a token`, ts);
    } else console.log(`   ${c.name}: build has no Turnstile sitekey; server-side Turnstile is covered by qa/fix_r1_api.mjs`);
    await f.click('form[data-step="1"] button[type=submit]');
    const s2 = await f.waitForSelector('form[data-step="2"]:not([hidden])', { timeout: 15000 }).then(() => true).catch(() => false);
    check(`${c.name}: step 1 saves and reveals step 2`, s2);
    const guide = await f.locator('form[data-step="2"] a[data-guide]').getAttribute('href').catch(() => null);
    check(`${c.name}: guide link shown after step 1`, /^\/assets\/guides\/first-time-buyer-checklist\.pdf\?v=[0-9a-f]{10}$/.test(String(guide)), String(guide));
    let done = false;
    if (s2) { await f.fill('#enquire-phone', '07700 900456'); await f.selectOption('#enquire-time', { index: 1 }); await f.click('form[data-step="2"] button[type=submit]'); done = await f.waitForSelector('[data-done]:not([hidden])', { timeout: 30000 }).then(() => true).catch(() => false); }
    else console.log('   step1 message:', await f.$eval('form[data-step="1"] .formmsg', (x) => x.textContent));
    check(`${c.name}: step 2 requests callback and confirms`, done);
    if (done) check(`${c.name}: confirmation says what happens next, no timescale`, await f.$eval('[data-done]', (x) => /What happens next/.test(x.innerText) && !/within|hours|minutes|today/i.test(x.innerText)));
    const fm = await f.$$eval('form[data-step]', (fs) => fs.every((x) => x.method === 'post' && /\/api\//.test(x.action)));
    check(`${c.name}: forms post to the API (no GET leak without JS)`, fm);
    if (SHOTS) await f.screenshot({ path: `${SHOTS}/${c.name}_form-done.png` });
    fe = excuse403(fe, f403, `${c.name} form page`);
    check(`${c.name}: form page no errors`, !fe.length, fe[0] || '');
    await f.close();
  }
  if (c.name !== 'reduced') { // wow4: steps column, feature-row spacing, index rows, map labels, nav state on click
    const f = await ctx.newPage(); await f.goto(BASE + '/?track=0&noscene=1', { waitUntil: 'load' }); await f.waitForTimeout(1200);
    const st = await f.evaluate(() => { const lis = [...document.querySelectorAll('[data-how] li')]; return { dx: lis.map((li) => Math.round(li.querySelector('h3').getBoundingClientRect().left - li.getBoundingClientRect().left)), dots: lis.filter((li) => !/none|normal/.test(getComputedStyle(li, '::after').content)).length }; });
    check(`${c.name}: step headings start at the same x (fixed numeral column), no gutter dots`, Math.max(...st.dx) - Math.min(...st.dx) <= 1 && st.dots === 0, JSON.stringify(st));
    const fg = await f.evaluate(() => [...document.querySelectorAll('.feats .feat')].map((a) => Math.round(a.querySelector('p').getBoundingClientRect().top - a.querySelector('h3').getBoundingClientRect().bottom)));
    check(`${c.name}: feature rows have no dead gap between title and body (<= 40px)`, fg.every((g) => g >= 0 && g <= 40), fg.join(','));
    const lb = await f.evaluate(() => { const t = document.querySelector('.map .rlabel[data-region="east-suffolk"]').getBBox(); const hit = [...document.querySelectorAll('.map .pt__dot')].filter((d) => { const x = +d.getAttribute('cx'), y = +d.getAttribute('cy'); return x + 1.4 > t.x && x - 1.4 < t.x + t.width && y + 1.4 > t.y && y - 1.4 < t.y + t.height; }).length; const L = document.querySelector('.map [data-england]'); return { hit, inland: L.isPointInFill(new DOMPoint(t.x + t.width - 2, t.y + t.height / 2)), lead: !!document.querySelector('.map .rlead') }; });
    check(`${c.name}: map "East Suffolk" label sits inland on a leader, clear of every dot`, lb.hit === 0 && lb.inland && lb.lead, JSON.stringify(lb));
    { const mb = await f.evaluate(() => { const m = document.querySelector('[data-mbar]'); const cs = getComputedStyle(m); return { bg: cs.backgroundColor, img: cs.backgroundImage, border: cs.borderTopWidth, vt: getComputedStyle(document.querySelector('.hdr')).viewTransitionName }; });
      check(`${c.name}: sticky callback sits on a solid navy strip; header is its own transition layer`, (c.name === 'desktop' || mb.bg === 'rgb(11, 26, 61)') && mb.vt === 'hdr', JSON.stringify(mb)); }
    if (c.name !== 'desktop') {
      const room = await f.evaluate(() => { const b = document.querySelector('[data-mbar]').getBoundingClientRect(), ft = document.querySelector('.ftr'); const last = [...ft.querySelectorAll('a, p, li')].filter((e) => e.getBoundingClientRect().height > 0).pop().getBoundingClientRect(); return { pad: parseFloat(getComputedStyle(ft).paddingBottom), bar: Math.round(b.height), gap: Math.round(ft.getBoundingClientRect().bottom - last.bottom) }; });
      check(`${c.name}: the page ends above the sticky callback (footer room >= bar height)`, room.gap >= room.bar, JSON.stringify(room));
      await f.goto(BASE + '/homes-for-sale', { waitUntil: 'load' }); await f.waitForTimeout(400);
      const hid = await f.evaluate(async () => { const fm = document.querySelector('[data-form]'); scrollTo(0, fm.getBoundingClientRect().top + scrollY - 100); await new Promise((r) => setTimeout(r, 500)); return { formInView: fm.getBoundingClientRect().top < innerHeight, on: document.querySelector('[data-mbar]').classList.contains('is-on') }; });
      check(`${c.name}: sticky callback hides while the in-page form is in view`, hid.formInView && !hid.on, JSON.stringify(hid));
      await f.goto(BASE + '/?track=0&noscene=1', { waitUntil: 'load' }); await f.waitForTimeout(800);
    }
    if (c.name === 'desktop') {
      await f.goto(BASE + '/about?track=0', { waitUntil: 'load' }); await f.waitForTimeout(600);
      const ah = await f.evaluate(() => { const t = document.querySelector('.phero__txt'), ph = document.querySelector('.phero__ph'), im = ph && ph.querySelector('img'); if (!ph) return null; const a = t.firstElementChild.getBoundingClientRect(), b = t.lastElementChild.getBoundingClientRect(), r = ph.getBoundingClientRect(); return { dt: Math.round(Math.abs(a.top - r.top)), db: Math.round(Math.abs(b.bottom - r.bottom)), w: Math.round(r.width), half: r.left > innerWidth / 2 - 40, loaded: im.complete && im.naturalWidth > 0, fit: getComputedStyle(im).objectFit }; });
      check('desktop: /about hero has a photo in its right half, top and bottom level with the text (<=12px)', ah && ah.half && ah.loaded && ah.fit === 'cover' && ah.dt <= 12 && ah.db <= 12 && ah.w > 300, JSON.stringify(ah));
      await f.goto(BASE + '/?track=0&noscene=1', { waitUntil: 'load' }); await f.waitForTimeout(1200);
    }
    if (c.name === 'desktop') {
      const rows = await f.$$('[data-index] .index__row'); const r = await rows[1].boundingBox();
      await f.evaluate((y) => window.__afvLenis.scrollTo(y, { immediate: true }), r.y + (await f.evaluate(() => scrollY)) - 300); await f.waitForTimeout(500);
      const before = await f.evaluate(() => [...document.querySelectorAll('.index__t')].map((t) => Math.round(t.getBoundingClientRect().left)));
      const r2 = await rows[1].boundingBox(); await f.mouse.move(r2.x + 300, r2.y + r2.height / 2, { steps: 6 }); await f.waitForTimeout(700);
      const after = await f.evaluate(() => [...document.querySelectorAll('.index__t')].map((t) => Math.round(t.getBoundingClientRect().left)));
      check('desktop: index titles keep one x on hover (only the arrow moves)', new Set([...before, ...after]).size === 1, `${before} / ${after}`);
      await f.mouse.move(5, 5);
      await f.goto(BASE + '/about?track=0', { waitUntil: 'load' }); await f.waitForTimeout(400);
      await f.hover('.nav a[href="/areas"]'); await f.waitForTimeout(300);
      const nav = await f.evaluate(() => ({ cur: [...document.querySelectorAll('.nav a[aria-current="page"]')].map((a) => a.getAttribute('href')), pill: [...document.querySelectorAll('.nav a')].filter((a) => getComputedStyle(a).backgroundColor !== 'rgba(0, 0, 0, 0)').map((a) => a.getAttribute('href')) }));
      check('desktop: on /about only About has aria-current and the active style (hovering Areas adds no pill)', nav.cur.length === 1 && nav.cur[0] === '/about' && nav.pill.length === 1 && nav.pill[0] === '/about', JSON.stringify(nav));
      await f.mouse.move(5, 400);
    } else {
      const ix = await f.evaluate(() => ({ float: !!document.querySelector('.index__float'), rows: [...document.querySelectorAll('[data-index] .index__row')].map((r) => { const a = r.getBoundingClientRect(), ph = r.querySelector('.index__ph').getBoundingClientRect(), t = r.querySelector('.index__t').getBoundingClientRect(); return { full: Math.abs(ph.width - a.width) <= 2, above: ph.bottom <= t.top }; }) }));
      check(`${c.name}: index rows stack a full-width photo above the text, no follow photo`, !ix.float && ix.rows.length >= 1 && ix.rows.every((x) => x.full && x.above), JSON.stringify(ix));
    }
    await f.close();
  }
  if (c.name !== 'reduced') { // per device: the lead page header button, and on phones the guides strip
    const f = await ctx.newPage(); await f.goto(BASE + '/sell-a-home', { waitUntil: 'load' }); await f.waitForTimeout(600);
    { const hb = await f.evaluate(() => { const b = document.querySelector('.lp-hdr .btn'), r = b.getBoundingClientRect(), lh = parseFloat(getComputedStyle(b).lineHeight) || 20; return { h: Math.round(r.height), lines: b.getClientRects().length, wrap: b.scrollHeight > b.clientHeight + 1 || r.height > 2 * lh + 20, right: Math.round(innerWidth - r.right) }; });
      check(`${c.name}: lead page header "Request a callback" button on one line, inside the viewport`, !hb.wrap && hb.right >= 0 && hb.h <= 48, JSON.stringify(hb)); }
    if (c.name !== 'desktop') {
      await f.goto(BASE + '/?track=0&noscene=1', { waitUntil: 'load' }); await f.waitForTimeout(800);
      const sp = await f.evaluate(async () => { const s = document.querySelector('[data-strip]'); s.scrollIntoView({ block: 'center' }); await new Promise((r) => setTimeout(r, 400)); const sr = s.getBoundingClientRect(), it = [...s.querySelectorAll('.strip__item')].map((x) => x.getBoundingClientRect()); const peek = it[1] ? Math.max(0, Math.min(sr.right, it[1].right) - it[1].left) / it[1].width : 0; const dots = [...document.querySelectorAll('.strip__dots button')]; dots[1] && dots[1].click(); await new Promise((r) => setTimeout(r, 900)); return { snap: getComputedStyle(s).scrollSnapType, peek: +peek.toFixed(2), dots: dots.length, moved: s.scrollLeft > 50, cur: dots.findIndex((d) => d.getAttribute('aria-current') === 'true') }; });
      check(`${c.name}: guides strip scroll-snaps, the next card peeks (>= 15%), dots move it`, /x mandatory/.test(sp.snap) && sp.peek >= 0.15 && sp.dots === 3 && sp.moved && sp.cur === 1, JSON.stringify(sp));
    }
    await f.close();
  }
  if (c.name === 'desktop') {
    const f = await ctx.newPage(); await f.goto(BASE + '/contact?category=investing', { waitUntil: 'load' });
    const vals = await f.$$eval('#enquire-cat option', (o) => o.map((x) => x.value).filter(Boolean));
    check('contact category selector has exactly the 9 values', vals.join() === 'buying,selling,rentals,wholesaling,investing,repossession,contractor,estate-agent,professional', vals.join());
    check('contact ?category= preselects', (await f.$eval('#enquire-cat', (s) => s.value)) === 'investing');
    await f.click('form[data-step="1"] button[type=submit]');
    check('empty submit shows validation, no request', await f.$eval('#enquire-name', (s) => s.getAttribute('aria-invalid')) === 'true');
    await f.goto(BASE + '/facing-repossession', { waitUntil: 'load' });
    const box = await f.evaluate(() => { const h = document.querySelector('.helpbox'); const form = document.querySelector('[data-form]'); return h && { links: h.querySelectorAll('a').length, above: h.getBoundingClientRect().top < form.getBoundingClientRect().top, text: h.innerText }; });
    check('repossession: free-help box above the form with 6+ links', box && box.links >= 6 && box.above && /not a debt adviser/.test(box.text));
    const body = await f.evaluate(() => document.body.innerText);
    check('repossession: free-help PDF linked directly in the help box', await f.$('.helpbox a[href^="/assets/guides/repossession-free-help-guide.pdf?v="]').then((x) => !!x));
    check('repossession: no animated film, no play button', !(await f.$('[data-video], .video__play, video')));
    check('repossession: h1 before the help box', await f.evaluate(() => !!(document.querySelector('h1').compareDocumentPosition(document.querySelector('.helpbox')) & Node.DOCUMENT_POSITION_FOLLOWING)));
    await f.goto(BASE + '/sell-a-home', { waitUntil: 'load' });
    { const v = await f.evaluate(() => { const fr = document.querySelector('.vid .video'); const i = fr && fr.querySelector('.ph img'); const r = fr && fr.getBoundingClientRect(); return fr && { still: !!i && getComputedStyle(i).objectFit === 'cover', ratio: +(r.width / r.height).toFixed(2), play: !!document.querySelector('.video__play,[data-video]'), video: !!document.querySelector('video'), film: /16-second|animated film|coming soon/i.test(document.body.innerText) }; });
      check('lead page: 16:9 photoreal still frame, no film, play button, video or "coming soon"', v && v.still && Math.abs(v.ratio - 1.78) < 0.02 && !v.play && !v.video && !v.film, JSON.stringify(v)); }
    await f.waitForTimeout(1500);
    check('lead page: no motion libraries (calm, form-first)', await f.evaluate(() => !window.gsap && !window.Lenis && !document.querySelector('script[src*="gsap"]')));
    { const r = await fetch(BASE + '/assets/video/afv-film.webm'); check('old animated film file removed', r.status === 404 || !(r.headers.get('content-type') || '').includes('video'), String(r.status)); }
    await f.goto(BASE + '/?track=0&noscene=1', { waitUntil: 'load' });
    await f.waitForTimeout(800);
    check('home: no areas marquee (removed in wow2; area names live in the map and region list)', await f.evaluate(() => !document.querySelector('[data-marquee], [data-marquee-btn]')));
    const help = await f.evaluate(() => ({ feats: [...document.querySelectorAll('.feats .feat')].map((a) => [a.getAttribute('href'), !!a.querySelector('.feat__ph img'), a.querySelector('h3').textContent]), index: [...document.querySelectorAll('[data-index] .index__row')].map((a) => [a.getAttribute('href'), /^\/assets\/img\/gen\/[\w-]+\.webp\?v=[0-9a-f]{10}$/.test(a.getAttribute('data-img') || ''), !!a.querySelector('img')]) }));
    const wantSvc = PATHS.includes('/rentals') ? 8 : 6; // the 2 held regulated services have no row while unregistered
    check(`who we help: ${wantSvc} services as 3 alternating feature rows with photos + an index, every row linked`, help.feats.length === 3 && help.feats.every((x) => x[0] && x[1]) && help.feats.length + help.index.length === wantSvc && help.index.every((x) => x[0] && x[1] && x[2]), JSON.stringify(help));
    if (c.name === 'desktop') {
      const row = await f.$('[data-index] .index__row'); const rb = await row.boundingBox();
      await f.evaluate((y) => window.__afvLenis ? window.__afvLenis.scrollTo(y, { immediate: true }) : scrollTo(0, y), rb.y + (await f.evaluate(() => scrollY)) - 300); await f.waitForTimeout(500);
      const r2 = await row.boundingBox(); await f.mouse.move(r2.x + 200, r2.y + r2.height / 2, { steps: 6 }); await f.mouse.move(r2.x + 420, r2.y + r2.height / 2 + 8, { steps: 6 }); await f.waitForTimeout(800);
      // the photo sits in the row's reserved right-hand slot, follows the cursor vertically, and never overlaps any row's title or description
      const fl = await f.evaluate(() => { const e = document.querySelector('.index__float'), i = e && e.querySelector('img'), b = e && e.getBoundingClientRect(), row = document.querySelector('[data-index] .index__row'), slot = row.querySelector('.index__slot').getBoundingClientRect(); const hit = (a) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom; const covers = [...document.querySelectorAll('.index__t, .index__d')].filter((t) => hit(t.getBoundingClientRect())).length; return e && { on: e.classList.contains('is-on'), op: +getComputedStyle(e).opacity, src: i.getAttribute('src'), want: row.getAttribute('data-img'), loaded: i.complete && i.naturalWidth > 0, x: Math.round(b.left), slot: Math.round(slot.left), cy: Math.round(b.top + b.height / 2), inView: b.top >= 0 && b.bottom <= innerHeight, covers }; });
      check('who we help index: hovering a row shows its photo in the right-hand slot, covering no title or description', fl && fl.on && fl.op > 0.95 && fl.src === fl.want && fl.loaded && Math.abs(fl.x - fl.slot) <= 2 && fl.inView && fl.covers === 0 && Math.abs(fl.cy - (r2.y + r2.height / 2 + 8)) < 40, JSON.stringify(fl));
      await f.mouse.move(5, 5); await f.waitForTimeout(500);
      check('who we help index: the photo hides when the pointer leaves', await f.evaluate(() => !document.querySelector('.index__float').classList.contains('is-on')));
    }
    const labels = await f.$$eval('.map text', (ts) => ts.map((t) => t.getBBox()).map((b) => [b.x, b.y, b.width, b.height]));
    const overlap = labels.some((a, i) => labels.some((b, j) => i < j && a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3]));
    check('map: no region labels overlap', labels.length === 4 && !overlap);
    check('map: England outline + 11 area links + 4 region halos, no lenses or corridor lines', await f.evaluate(() => !!document.querySelector('.map .coast') && document.querySelectorAll('.map [data-pt]').length === 11 && document.querySelectorAll('.map [data-halo]').length === 4 && !document.querySelector('.map .lens, .map [data-route]')));
    // true positions: every point lies on England's land (or within 2 map units of its coast), with the outline's own projection
    { const off = await f.evaluate(() => { const L = document.querySelector('.map [data-england]'); return [...document.querySelectorAll('.map .pt__dot')].filter((d) => { const x = +d.getAttribute('cx'), y = +d.getAttribute('cy'); return ![[0, 0], [2, 0], [-2, 0], [0, 2], [0, -2]].some(([dx, dy]) => L.isPointInFill(new DOMPoint(x + dx, y + dy))); }).map((d) => d.parentNode.getAttribute('data-name')); });
      check('map: all 11 points sit on England (none over Wales or the sea)', !off.length, off.join(', ')); }
    {
      const gh = await f.evaluate(() => { const h = document.querySelector('#blog-h').getBoundingClientRect(), a = document.querySelector('.head--guides .more').getBoundingClientRect(), s = document.querySelector('[data-strip]').getBoundingClientRect(); return { right: Math.round(Math.abs(a.right - s.right)), below: Math.round(h.bottom - a.bottom) }; });
      check('desktop: "Read all guides" right-aligned with the strip and on the heading baseline', gh.right <= 2 && gh.below >= 0 && gh.below <= 24, JSON.stringify(gh));
    }
    await f.goto(BASE + '/facing-repossession', { waitUntil: 'load' });
    check('repossession: no sale-and-rent-back offer, no fear words', /do not offer sale-and-rent-back/.test(body) && !/before it's too late|lose everything|stop repossession/i.test(body));
    await f.close();
  }
  await ctx.close();
}
// ---- desktop column alignment (Jeevana lesson 2026-11-14): shared top and bottom edges, tolerance 12 px
for (const vp of part('columns') ? [{ width: 1440, height: 900 }, { width: 1280, height: 800 }, { width: 1024, height: 768 }] : []) {
  const ctx = await browser.newContext({ viewport: vp }); const p = await ctx.newPage(); const tag = `${vp.width}px`;
  const settle = async (path) => { await p.goto(BASE + path, { waitUntil: 'load' }); await p.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 25)); } window.scrollTo(0, 0); }); await p.waitForTimeout(600); };
  // EDG: a column's content edges = first visible child's top, last visible child's bottom (margins excluded)
  await settle('/about');
  const ab = await p.evaluate(() => { const EDG = (el) => { const k = [...el.children].filter((c) => getComputedStyle(c).display !== 'none'); const a = k[0].getBoundingClientRect(), b = k[k.length - 1].getBoundingClientRect(); return [a.top, b.bottom]; }; const g = document.querySelector('main .split'); const [t, ph] = g.children; const r = ph.getBoundingClientRect(), im = ph.querySelector('img'), i = { width: im.offsetWidth, height: im.offsetHeight }; /* layout box: the motion layer's parallax scale/translate is clipped by the frame */ if (getComputedStyle(ph).overflow !== 'hidden') return { clip: false }; const [tt, tb] = EDG(t); return { dt: Math.abs(tt - r.top), db: Math.abs(tb - r.bottom), fill: Math.abs(i.height - r.height) + Math.abs(i.width - r.width), fit: getComputedStyle(ph.querySelector('img')).objectFit }; });
  check(`${tag} /about photo and text share top and bottom (<=12px)`, ab.dt <= 12 && ab.db <= 12, JSON.stringify(ab));
  check(`${tag} /about photo fills its frame with object-fit: cover`, ab.fill <= 2 && ab.fit === 'cover', JSON.stringify(ab));
  const fp = await p.evaluate(() => { const f = document.createElement('figure'); f.className = 'founder-photo'; const i = document.createElement('img'); f.append(i); document.querySelector('main').append(f); const v = getComputedStyle(i).objectFit; f.remove(); return v; });
  check(`${tag} /about founder photo slot uses object-fit: contain`, fp === 'contain', fp);
  for (const lp of ['/first-time-buyers', '/buy-a-home', '/sell-a-home', '/property-wholesaling', '/facing-repossession', '/rentals']) {
    await settle(lp);
    const m = await p.evaluate(() => { const EDG = (el) => { const k = [...el.children].filter((c) => getComputedStyle(c).display !== 'none'); const a = k[0].getBoundingClientRect(), b = k[k.length - 1].getBoundingClientRect(); return [a.top, b.bottom]; }; const [l, r] = document.querySelector('.lp .split').children; const [lt, lb] = EDG(l), [rt, rb] = EDG(r); const side = r.querySelector('.lp-side'); return { dt: Math.round(Math.abs(lt - rt)), db: Math.round(Math.abs(lb - rb)), side: side && getComputedStyle(side).display !== 'none' ? Math.round(side.getBoundingClientRect().height) : 0, fit: side ? getComputedStyle(side.querySelector('img')).objectFit : '' }; });
    // >= 1200 px: form + photo filling the rest (>= 160 px, object-fit: cover); 1024-1199 px: the form card itself stretches
    check(`${tag} ${lp} columns equal height (<=12px), ${vp.width >= 1200 ? 'photo fills the rest' : 'form card stretches'}`, m.dt <= 12 && m.db <= 12 && (vp.width >= 1200 ? m.side >= 160 && m.fit === 'cover' : m.side === 0), JSON.stringify(m));
  }
  // card grids (operator 2026-11-24): per visual row, equal card heights, equal image heights (+-1px), equal title tops (+-2px)
  if (vp.width !== 1280) for (const [path, sel] of [['/blog', '.cards--post'], ['/', '.strip'], ['/areas', '.cards--text']]) {
    await settle(path);
    const g = await p.evaluate((sel) => [...document.querySelectorAll(sel)].map((grid) => { const rows = {}; for (const c of grid.children) { const r = c.getBoundingClientRect(); const k = Math.round(r.top); const img = c.querySelector('.ph img'); const ph = c.querySelector('.ph'); const t = c.querySelector('h3'); (rows[k] = rows[k] || []).push({ h: r.height, ih: img ? img.getBoundingClientRect().height : (ph ? ph.getBoundingClientRect().height : 0), it: img ? img.getBoundingClientRect().top : 0, tt: t ? t.getBoundingClientRect().top : 0, fit: img ? getComputedStyle(img).objectFit : 'cover' }); } return Object.values(rows); }), sel);
    const spread = (a, k) => Math.max(...a.map((x) => x[k])) - Math.min(...a.map((x) => x[k]));
    const rows = g.flat().filter((r) => r.length > 1);
    const bad = rows.map((r) => ({ n: r.length, img: +spread(r, 'ih').toFixed(1), imgTop: +spread(r, 'it').toFixed(1), title: +spread(r, 'tt').toFixed(1), card: +spread(r, 'h').toFixed(1), cover: r.every((x) => x.fit === 'cover') })).filter((x) => x.img > 1 || x.imgTop > 1 || x.title > 2 || x.card > 1 || !x.cover);
    check(`${tag} ${path} ${sel}: each row has equal image heights (+-1px), title tops (+-2px), card heights`, rows.length > 0 && !bad.length, `${rows.length} rows${bad.length ? ' ' + JSON.stringify(bad) : ''}`);
  }
  if (vp.width !== 1280) { await settle('/blog'); const ar = await p.evaluate(() => [...document.querySelectorAll('.cards--post .ph')].map((x) => { const r = x.getBoundingClientRect(); return +(r.width / r.height).toFixed(2); })); check(`${tag} /blog thumbnails are all 16:10`, ar.length >= 3 && ar.every((x) => Math.abs(x - 1.6) < 0.02), ar.join(',')); }
  await settle('/');
  // who we help feature rows: the text column's numeral top and CTA bottom share the photo's top and bottom edges
  const fr = await p.evaluate(() => [...document.querySelectorAll('.feats .feat')].map((a) => { const ph = a.querySelector('.feat__ph').getBoundingClientRect(), n = a.querySelector('.feat__n').getBoundingClientRect(), go = a.querySelector('.go').getBoundingClientRect(), im = a.querySelector('.feat__ph img'); return { dt: Math.round(Math.abs(n.top - ph.top)), db: Math.round(Math.abs(go.bottom - ph.bottom)), w: Math.round(ph.width), h: Math.round(ph.height), fit: getComputedStyle(im).objectFit, side: ph.left < a.querySelector('.feat__txt').getBoundingClientRect().left ? 'L' : 'R' }; }));
  check(`${tag} home feature rows: text top/bottom level with the photo (<=12px), photos alternate sides and vary in size`, fr.length === 3 && fr.every((x) => x.dt <= 12 && x.db <= 12 && x.fit === 'cover') && fr.map((x) => x.side).join('') === 'LRL' && new Set(fr.map((x) => (x.w / x.h).toFixed(2))).size === 3, JSON.stringify(fr));
  const ar = await p.evaluate(() => { const [map, txt] = document.querySelector('.areas-grid').children; return Math.round(Math.abs(map.getBoundingClientRect().top - txt.getBoundingClientRect().top)); });
  check(`${tag} home areas map top-aligned with its text (<=12px)`, ar <= 12, `${ar}px`);
  await ctx.close();
}
await browser.close();

// ---- content gates (claims)
const allText = (await Promise.all(PATHS.map((p) => fetch(BASE + p).then((r) => r.text())))).join('\n').replace(/<script[\s\S]*?<\/script>/g, '');
const banned = ['we buy any house', 'cash buyer', 'best price', 'highest price', 'guaranteed', 'within 7 days', 'in 24 hours', 'offers over', 'best offer', 'rated', 'award', 'trusted by', 'years of experience', 'testimonial'];
const lower = allText.toLowerCase(); const hits = banned.filter((b) => new RegExp(`\\b${b}\\b`).test(lower));
check('no banned claim phrases on any page', !hits.length, hits.join(', '));
check('no ad pixels or third-party trackers', !/facebook\.net|googletagmanager|google-analytics|doubleclick|googleadservices/.test(allText));
check('privacy notice linked from every form', !PATHS.some(() => false) && (allText.match(/data-step="1"/g) || []).length <= (allText.match(/class="consent">[^<]*<a href="\/privacy">/g) || []).length);

console.log(`\n${fails ? 'FAILED' : 'PASSED'}: ${results.length - fails}/${results.length} checks`);
const out = arg('--json', null); if (out) writeFileSync(out, JSON.stringify({ base: BASE, when: new Date().toISOString(), passed: results.length - fails, total: results.length, results }, null, 1));
process.exit(fails ? 1 : 0);
