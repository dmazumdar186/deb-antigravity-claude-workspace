// UX audit 1 Dec 2026 (.tmp/gj_audit_2026-12-01/ux.md) in REAL Chromium: the Worker (createHandler over the offline
// fakes) and the static build (build_site.py, fixture data) served from one local origin, as the board host is.
//   B1  sign-in form submitted by the browser: Chrome's own Origin header reaches the Worker and the POST is accepted;
//       the same flow with the page forced to `Referrer-Policy: no-referrer` gets 403 (the test sees the bug)
//   M1  Worker job list at ?page=2: once jobs.js runs, every role is listed and the stale server pager is hidden
//   H1  /cookies/ and /privacy/ on an iPhone 13 (390 px): no horizontal overflow, cookie banner within the viewport
//   M3  the employers page has no "Send your details" jump to the preview-only form; the CTA is the working mailto
// Skips (one skipped test) when Playwright or its Chromium is not installed.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createReadStream, existsSync, mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join, normalize, resolve } from 'node:path';
import { makeWorld, onWorldClock, REPO, seedJob } from './helpers.mjs';

const require = createRequire(import.meta.url);
let pw = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
let browser = null;
if (pw) {
  try { browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); } catch { browser = null; }
}
const SKIP = browser ? false : 'Playwright Chromium not available';

const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png', '.jpg': 'image/jpeg', '.mp4': 'video/mp4' };
const WORKER_PATH = /^\/(ie|uk)\/(account|jobs)(\/|$)/;

let site = null;
let scratch = null;
let server = null;
let base = '';
let world = null;
let forcePolicy = null; // B1 control run: overwrite the Worker's Referrer-Policy

async function setup() {
  scratch = mkdtempSync(join(existsSync(join(REPO, '.tmp')) ? join(REPO, '.tmp') : tmpdir(), 'gj_ux_audit_'));
  site = join(scratch, 'site');
  const b = spawnSync('python3', [join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py'), '--src', SRC, '--out', site, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')], { encoding: 'utf8' });
  assert.equal(b.status, 0, b.stdout + b.stderr);
  world = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef',
    HOST_SITE_MAP: JSON.stringify({ '127.0.0.1': 'ie' }), RATE_SIGNIN_PER_10MIN: '50',
  });
  for (let i = 0; i < 30; i++) seedJob(world, { id: `ie:strat:${5000 + i}`, title: `Ecologist ${i}` });
  server = createServer(async (req, res) => {
    const url = new URL(req.url, base);
    if (WORKER_PATH.test(url.pathname)) {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      const headers = new Headers();
      for (const [k, v] of Object.entries(req.headers)) if (typeof v === 'string') headers.set(k, v);
      headers.set('CF-Connecting-IP', '203.0.113.77');
      const r = await world.handler.fetch(new Request(url, { method: req.method, headers, body: ['GET', 'HEAD'].includes(req.method) ? undefined : Buffer.concat(chunks) }), world.env, {});
      const h = Object.fromEntries(r.headers);
      if (forcePolicy) h['referrer-policy'] = forcePolicy;
      res.writeHead(r.status, h);
      res.end(Buffer.from(await r.arrayBuffer()));
      return;
    }
    let p = normalize(decodeURIComponent(url.pathname));
    if (p.endsWith('/')) p += 'index.html';
    const f = join(site, p);
    if (!f.startsWith(site) || !existsSync(f) || !statSync(f).isFile()) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': TYPES[extname(f)] || 'application/octet-stream' });
    createReadStream(f).pipe(res);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
}

test('ux audit in real Chromium', { skip: SKIP }, async (t) => {
  await setup();
  try {
    await t.test('B1: the browser\'s own sign-in POST carries its Origin and is accepted; no-referrer would 403', async () => {
      const run = async () => {
        const ctx = await browser.newContext();
        const page = await ctx.newPage();
        let post = null;
        page.on('response', (r) => { if (r.request().method() === 'POST' && r.url().endsWith('/ie/account/sign-in')) post = { status: r.status(), origin: r.request().headers().origin }; });
        const nav = await page.goto(`${base}/ie/account/`);
        const policy = nav.headers()['referrer-policy'];
        await page.fill('form[action="/ie/account/sign-in"] input[name="email"]', 'someone@example.ie');
        world.advance(5000); // the time a person takes to type (the server clock of this test stands still)
        await Promise.all([page.waitForLoadState('load'), page.click('form[action="/ie/account/sign-in"] [type="submit"]')]);
        await page.waitForTimeout(300);
        const text = await page.locator('body').innerText();
        await ctx.close();
        return { policy, post, refused: /must be sent from the GreenJobs site/.test(text) };
      };
      const ok = await run();
      assert.equal(ok.policy, 'same-origin');
      assert.equal(ok.post && ok.post.origin, base, JSON.stringify(ok));
      assert.notEqual(ok.post.status, 403);
      assert.equal(ok.refused, false);
      assert.equal(world.db.q("SELECT count(*) AS n FROM audit_log WHERE action = 'account.bot_blocked'")[0].n, 0, 'a real browser is not taken for a bot');
      forcePolicy = 'no-referrer';
      try {
        const bad = await run();
        assert.equal(bad.post && bad.post.origin, 'null', 'control: Chrome sends Origin: null under no-referrer');
        assert.equal(bad.post.status, 403, 'control: and the Worker still refuses it');
      } finally {
        forcePolicy = null;
      }
    });

    await t.test('M1: ?page=2 on the Worker list: jobs.js lists every role and hides the stale server pager', async () => {
      const page = await onWorldClock(await browser.newPage({ viewport: { width: 1280, height: 900 } }));
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e)));
      await page.goto(`${base}/ie/jobs/?page=2`, { waitUntil: 'load' });
      await page.waitForFunction(() => document.querySelectorAll('[data-list] article.row').length >= 30, null, { timeout: 10000 });
      const m = await page.evaluate(() => ({ rows: document.querySelectorAll('[data-list] article.row').length, pagers: [...document.querySelectorAll('nav.pager')].filter((n) => n.offsetParent !== null).length, server: document.querySelectorAll('nav.pager').length }));
      await page.close();
      assert.deepEqual(errors, []);
      assert.equal(m.server, 1, 'the Worker still renders the pager for no-JS readers');
      assert.equal(m.rows, 30, 'every live role is listed');
      assert.equal(m.pagers, 0, 'no visible pager whose label would change without the list');
    });

    await t.test('H1: /cookies/ and /privacy/ on an iPhone 13 do not overflow; the cookie banner fits', async () => {
      const ctx = await browser.newContext({ ...pw.devices['iPhone 13'] });
      const page = await ctx.newPage();
      const bad = [];
      for (const path of ['/ie/cookies/', '/uk/cookies/', '/ie/privacy/', '/uk/privacy/']) {
        await page.goto(base + path, { waitUntil: 'load' });
        await page.waitForTimeout(700);
        const m = await page.evaluate(() => { const c = document.querySelector('.cookie'); return { vw: innerWidth, sw: document.documentElement.scrollWidth, cookieRight: c ? Math.round(c.getBoundingClientRect().right) : 0 }; });
        if (m.vw !== 390 || m.sw > 390 || m.cookieRight > 390) bad.push(`${path} ${JSON.stringify(m)}`);
      }
      await ctx.close();
      assert.deepEqual(bad, []);
    });

    await t.test('M3: the employers CTA no longer jumps to the preview-only form; it is the working mailto', () => {
      for (const ed of ['ie', 'uk']) {
        const html = readFileSync(join(site, ed, 'employers', 'index.html'), 'utf8');
        assert.equal(html.includes('href="#rates-form"'), false, `${ed}: no jump to the preview form`);
        assert.match(html, /<a class="btn btn--ghost" href="mailto:[^"?]+\?subject=Job%20posting%20details"[^>]*>Email your job details<\/a>/, ed);
      }
    });
  } finally {
    server && server.close();
    if (scratch) rmSync(scratch, { recursive: true, force: true });
  }
});

test.after(async () => { if (browser) await browser.close(); });
