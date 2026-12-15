// Quick job match privacy check: does the CV text the visitor pastes stay on the device?
// description: Serves the built site over a python http.server and drives headless
//   Chromium with a SYNTHETIC CV that carries the marker QJM-MARKER-7f3a. Every
//   request is recorded (cross-origin ones are aborted). Asserts the marker never
//   appears in any request URL, header or body, in localStorage, sessionStorage,
//   cookies or Cache Storage, and that the fit.js and lib.js sources contain no
//   network or storage API. Scenarios: typed input (JS on), no share link and no
//   fragment written, JS-off (form hidden, noscript present, forced submit sends
//   nothing), the "Open the full search" link (plain, no query), and history back
//   (no restored text, autocomplete off).
// inputs: optional site dir argument or SITE env (run_tests.sh passes a fresh build from src/; default: the site/ copy in
//   deliverables/greenjobs_redesign_2026-09-22); PORT env (default 8762).
// outputs: PASS / FAIL / INFO lines on stdout; exit 1 on any FAIL.
// Run: node tests/greenjobs_redesign/quick_match_privacy.test.mjs [site-dir]
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..');
const DELIV = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22');
const SITE = resolve(process.argv[2] || process.env.SITE || join(DELIV, 'site'));
const SRC = join(DELIV, 'src');
const PORT = Number(process.env.PORT || 8762);
const ORIGIN = `http://127.0.0.1:${PORT}`;
const JOBS = '/uk/jobs/index.html';

// Synthetic CV only. No real person, employer or contact detail.
const MARKER = 'QJM-MARKER-7f3a';
const MARKER_N = 'qjmmarker7f3a'; // lowercase, alphanumerics only: catches the tokenised form qjm.marker.7f3a too
const CV = [
  MARKER,
  'Synthetic test profile, not a real person. Ecologist with five years of Phase 1 habitat surveys and EIA chapters.',
  'GIS mapping and biodiversity net gain, Bristol.',
].join('\n');
// Matched by 7-character prefix so the stemmed term a link could carry (e.g. "biodiversit") counts.
const CV_WORDS = ['ecologist', 'habitat', 'surveys', 'biodiversity', 'bristol', 'mapping', 'chapters', 'synthetic', 'profile']
  .map((w) => w.slice(0, 7));
const norm = (s) => String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9]/g, '');

const results = [];
const check = (ok, label) => { results.push(ok); console.log((ok ? 'PASS  ' : 'FAIL  ') + label); };
const info = (label) => console.log('INFO  ' + label);

const require = createRequire(import.meta.url);
let chromium = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { ({ chromium } = require(mod)); break; } catch { /* try the next location */ }
}
// In CI (CI=true) or with GREENJOBS_REQUIRE_BROWSER=1 a missing browser is a failure, never a silent pass:
// this file is part of the mandatory offline pack (run_tests.sh step 5).
if (!chromium) {
  const required = process.env.CI === 'true' || process.env.GREENJOBS_REQUIRE_BROWSER === '1';
  console.log((required ? 'FAIL' : 'SKIP') + '  quick match privacy: playwright is not installed');
  process.exit(required ? 1 : 0);
}
if (!existsSync(join(SITE, 'uk', 'jobs', 'index.html'))) {
  console.log(`FAIL  quick match privacy: no built jobs page under ${SITE}`); process.exit(1);
}

// Record every request; allow only the local origin, abort everything else.
// stripScripts: emulate JS-off by removing every executable <script> from the HTML document.
// (Playwright's element actions need page JS, so javaScriptEnabled:false cannot drive the page.)
const SCRIPT_RE = /<script\b(?![^>]*type="application\/json")[^>]*>[\s\S]*?<\/script>/gi;
function instrument(ctx, stripScripts = false) {
  const log = [];
  ctx.route('**/*', async (route) => {
    const req = route.request();
    const url = req.url();
    const local = url === ORIGIN || url.startsWith(ORIGIN + '/');
    log.push({ method: req.method(), url, headers: req.headers(), post: req.postData() || '', blocked: !local });
    if (!local) return route.abort();
    if (stripScripts && req.resourceType() === 'document') {
      const resp = await route.fetch();
      return route.fulfill({ response: resp, body: (await resp.text()).replace(SCRIPT_RE, '') });
    }
    return route.continue();
  });
  return log;
}
const leaks = (entries, needle) => entries.filter((e) =>
  norm(e.url).includes(needle) || norm(JSON.stringify(e.headers)).includes(needle) || norm(e.post).includes(needle));
const cvWordLeaks = (entries) => entries.filter((e) => {
  let decoded = e.url;
  try { decoded = decodeURIComponent(e.url); } catch { /* keep raw */ }
  const q = new URL(e.url).search.toLowerCase();
  return CV_WORDS.some((w) => decoded.toLowerCase().includes(w) || q.includes(w));
});

// Everything the page can persist on this device, values included (values are never printed).
async function stored(page, ctx) {
  const items = await page.evaluate(async () => {
    const out = [];
    try {
      for (const [n, s] of [['localStorage', window.localStorage], ['sessionStorage', window.sessionStorage]]) {
        for (let i = 0; i < s.length; i++) { const k = s.key(i); out.push([n, k, s.getItem(k)]); }
      }
    } catch (e) { out.push(['error', 'storage', String(e)]); }
    out.push(['document.cookie', 'cookie', document.cookie]);
    try {
      for (const k of await caches.keys()) {
        const c = await caches.open(k);
        for (const r of await c.keys()) out.push(['cache', k, r.url]);
      }
    } catch { /* Cache Storage unavailable */ }
    return out;
  });
  for (const c of await ctx.cookies()) items.push(['context.cookie', c.name, c.value]);
  return items;
}
const storedHits = (items) => items.filter(([, , v]) => norm(v).includes(MARKER_N));

async function typeCv(page) {
  await page.goto(ORIGIN + JOBS, { waitUntil: 'load' });
  await page.waitForFunction(() => !!window.GJFit, null, { timeout: 15000 });
  await page.fill('#fit-q', CV);
  await page.waitForSelector('[data-fit-out] .hit', { timeout: 15000 });
}

async function scenarioTyped(browser) {
  console.log('--- A: typed CV, JS on');
  const ctx = await browser.newContext({ serviceWorkers: 'block' });
  const log = instrument(ctx);
  const page = await ctx.newPage();
  await typeCv(page);
  check(leaks(log, MARKER_N).length === 0, `A1 marker absent from every request URL, header and body (${log.length} requests)`);
  check(log.filter((e) => e.blocked).length === 0, `A2 no cross-origin request (${log.filter((e) => e.blocked).length} attempted)`);
  const sw = await page.evaluate(async () => (navigator.serviceWorker ? (await navigator.serviceWorker.getRegistrations()).length : 0));
  check(sw === 0, `A3 no service worker registered (${sw})`);
  const st = await stored(page, ctx);
  check(storedHits(st).length === 0, `A4 marker absent from localStorage, sessionStorage, cookies, Cache Storage (${st.length} entries inspected)`);
  const link = page.locator('[data-fit-out] a', { hasText: 'Open the full search' });
  const href = await link.getAttribute('href');
  check(!!href && href.indexOf('?') < 0 && href.indexOf('#') < 0 && leaks([{ url: new URL(href, ORIGIN).href, headers: {}, post: '' }], MARKER_N).length === 0,
    `A5 "Open the full search" links to the plain jobs page: no query, no fragment, no marker (href ${href})`);

  // E: clicking the link is a navigation to our own server; does a query or a CV word travel with it?
  const clickFrom = log.length;
  await Promise.all([page.waitForNavigation({ waitUntil: 'load' }), link.click()]);
  const linkReqs = log.slice(clickFrom);
  const queries = linkReqs.map((e) => new URL(e.url).search).filter((q) => q);
  const cvWords = cvWordLeaks(linkReqs);
  check(queries.length === 0 && cvWords.length === 0,
    `E1 clicking "Open the full search" sends no query string and no CV-derived word (${linkReqs.length} requests; query strings sent: ${queries.length})`);
  await ctx.close();
}

async function scenarioShare(browser) {
  console.log('--- B: no share link; address bar never written; incoming #fit= cleared, not restored');
  const ctx = await browser.newContext({ serviceWorkers: 'block' });
  const log = instrument(ctx);
  const page = await ctx.newPage();
  await typeCv(page);
  const hash = await page.evaluate(() => location.hash);
  const search = await page.evaluate(() => location.search);
  check(hash === '' && search === '', `B1 typing writes nothing to the address bar (hash "${hash}", query "${search}")`);
  const shareControls = await page.locator('[data-fit-share], [data-fit-sharenote]').count();
  const shareText = await page.locator('text=Copy shareable link').count();
  check(shareControls === 0 && shareText === 0,
    `B2 no "Copy shareable link" control and no "link contains your search words" note (${shareControls + shareText} found)`);
  check(storedHits(await stored(page, ctx)).length === 0, 'B3 marker absent from storage after typing');
  // An old share link (#fit=...) must not restore any text, and its fragment must be cleared.
  // A fresh page: a goto that differs only by fragment is a same-document navigation and keeps the typed text.
  const legacy = await ctx.newPage();
  await legacy.goto(ORIGIN + JOBS + '#fit=ZWNvbG9naXN0', { waitUntil: 'load' });
  await legacy.waitForFunction(() => !!window.GJFit, null, { timeout: 15000 });
  await legacy.waitForTimeout(600);
  const restoredValue = await legacy.evaluate(() => document.getElementById('fit-q').value);
  const hashAfter = await legacy.evaluate(() => location.hash);
  check(restoredValue === '' && hashAfter === '',
    `B4 an incoming #fit= link restores no text and the fragment is cleared (textarea length ${restoredValue.length}, hash "${hashAfter}")`);
  check(leaks(log, MARKER_N).length === 0, `B5 no request in the share flow carries the marker (${log.length} requests)`);
  await ctx.close();
}

async function scenarioNoJs(browser) {
  console.log('--- C: JavaScript off');
  const ctx = await browser.newContext({ serviceWorkers: 'block' });
  const log = instrument(ctx, true);
  const page = await ctx.newPage();
  await page.goto(ORIGIN + JOBS, { waitUntil: 'load' });
  check(!(await page.evaluate(() => !!window.GJFit)), 'C0 page scripts absent (fit.js never ran)');
  const hidden = await page.getAttribute('[data-fit-form]', 'hidden');
  check(hidden !== null, 'C1 the form is hidden in the HTML, so a JavaScript-off visitor has nothing to type into or press');
  const served = readFileSync(join(SITE, 'uk', 'jobs', 'index.html'), 'utf8');
  check(/<noscript>[\s\S]*?needs JavaScript[\s\S]*?<\/noscript>/.test(served),
    'C2 a <noscript> says the tool needs JavaScript so the CV stays on the device');
  check((await page.getAttribute('#fit-q', 'name')) === null, 'C3 the textarea has no name, so even a forced submit sends no CV field');
  // Force the submit a JS-off visitor cannot reach, with the CV in the box, and see what leaves the device.
  await page.evaluate((cv) => { document.getElementById('fit-q').value = cv; }, CV);
  const fixture = await page.evaluate(() => document.getElementById('fit-q').value);
  check(norm(fixture).includes(MARKER_N), 'C4 fixture: the CV text is in the textarea before the forced submit');
  await page.evaluate(() => { document.querySelector('[data-fit-form]').requestSubmit(); }).catch(() => { /* navigation may end the context */ });
  await page.waitForTimeout(1000);
  const leak = leaks(log, MARKER_N);
  check(leak.length === 0, `C5 marker absent from every request URL, header and body after a forced JS-off submit (${leak.length} requests carry it)`);
  for (const e of leak) {
    const where = [];
    if (norm(e.url).includes(MARKER_N)) where.push('request URL');
    for (const [k, v] of Object.entries(e.headers)) if (norm(v).includes(MARKER_N)) where.push(`header ${k}`);
    if (norm(e.post).includes(MARKER_N)) where.push('body');
    info(`C5 leaking request: ${e.method} ${new URL(e.url).pathname} to our origin; marker in ${where.join(', ')}`);
  }
  await ctx.close();
}

async function scenarioRestore(browser) {
  console.log('--- F: CV text after navigating away and back');
  const ctx = await browser.newContext({ serviceWorkers: 'block' });
  const page = await ctx.newPage();
  await typeCv(page);
  await page.goto(ORIGIN + '/uk/index.html', { waitUntil: 'load' });
  await page.goBack({ waitUntil: 'load' });
  await page.waitForFunction(() => !!window.GJFit, null, { timeout: 15000 });
  await page.waitForTimeout(600);
  const restored = await page.evaluate(() => document.querySelector('#fit-q').value);
  check(!norm(restored).includes(MARKER_N), `F1 CV text is not restored by history back (textarea length ${restored.length})`);
  const ac = [await page.getAttribute('#fit-q', 'autocomplete'), await page.getAttribute('[data-fit-form]', 'autocomplete')];
  check(ac[0] === 'off' && ac[1] === 'off', `F2 textarea and form carry autocomplete="off" (textarea "${ac[0]}", form "${ac[1]}")`);
  await ctx.close();
}

function staticChecks() {
  console.log('--- S: static checks on fit.js, lib.js and the served jobs page');
  const pat = /\bfetch\s*\(|XMLHttpRequest|sendBeacon|localStorage|sessionStorage|document\.cookie|indexedDB|WebSocket|EventSource|postMessage|caches\.|navigator\.share|new Image\(/;
  const files = [
    ['src/js/fit.js', join(SRC, 'js', 'fit.js')], ['src/js/lib.js', join(SRC, 'js', 'lib.js')],
    ['site/js/fit.js', join(SITE, 'js', 'fit.js')], ['site/js/lib.js', join(SITE, 'js', 'lib.js')],
  ];
  for (const [label, p] of files) {
    const lines = readFileSync(p, 'utf8').split('\n');
    const hits = lines.map((l, i) => [i + 1, l]).filter(([, l]) => pat.test(l));
    check(hits.length === 0, `S ${label}: no network, storage or cookie API (${hits.length} matches${hits.length ? ' at lines ' + hits.map((h) => h[0]).join(',') : ''})`);
  }
  // fit.js must never put the typed text, or a term from it, into the URL: no "#fit=" + value
  // (the old share write), no "?q=" + term (the old search link), no encodeFit/decodeFit.
  // Reading or clearing an old #fit= fragment is allowed.
  const writes = readFileSync(join(SRC, 'js', 'fit.js'), 'utf8').split('\n').map((l, i) => [i + 1, l])
    .filter(([, l]) => /'#fit='\s*\+|\?q=|encodeFit|decodeFit/.test(l));
  check(writes.length === 0, `S src/js/fit.js writes no #fit= fragment and no ?q= term (${writes.length} matches${writes.length ? ' at lines ' + writes.map((h) => h[0]).join(',') : ''})`);
  const html = readFileSync(join(SITE, 'uk', 'jobs', 'index.html'), 'utf8');
  // Only tags that fetch a resource count; canonical and hreflang <link> tags are not loads.
  const loadTags = [...html.matchAll(/<(script|img|iframe|link)\b[^>]*>/gi)].map((m) => m[0])
    .filter((t) => /^<(script|img|iframe)\b/i.test(t) || /\brel="(stylesheet|preload|modulepreload|icon|prefetch)"/i.test(t));
  const ext = loadTags.map((t) => (t.match(/\b(?:src|href)="(https?:\/\/[^"]+)"/i) || [])[1]).filter(Boolean);
  check(ext.length === 0, `S served jobs page: no external script, image, frame or stylesheet (${ext.length} of ${loadTags.length} resource tags)`);
  const ga = (html.match(/googletagmanager|gtag\(|google-analytics|gj-ga4/g) || []).length;
  info(`S served jobs page: analytics markers present: ${ga}`);
}

// Start the static server.
const server = spawn('python3', ['-m', 'http.server', String(PORT), '--bind', '127.0.0.1', '--directory', SITE], { stdio: 'ignore' });
let browser = null;
try {
  for (let i = 0; i < 50; i++) {
    // HEAD: an unread GET body crashed undici (assert !this.paused) and orphaned the server.
    try { const r = await fetch(ORIGIN + JOBS, { method: 'HEAD' }); if (r.ok) break; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100));
  }
  staticChecks();
  browser = await chromium.launch();
  await scenarioTyped(browser);
  await scenarioShare(browser);
  await scenarioNoJs(browser);
  await scenarioRestore(browser);
} catch (err) {
  check(false, 'run aborted: ' + String(err && err.message ? err.message : err).split('\n')[0]);
} finally {
  if (browser) await browser.close();
  server.kill();
}
const failed = results.filter((ok) => !ok).length;
console.log(`\n${results.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
