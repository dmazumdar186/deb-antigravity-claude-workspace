// G76 (28 Dec 2026) in REAL Chromium: the apply form on the Worker's own job page, with the static build's own JS, as a
// guest and as a signed-in candidate (prefilled, saved CV offered, application linked). NOT skippable: without Chromium
// this test fails. The session cookie is __Host- (https only), so the local http server adds it to the browser's requests.

import { after, test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { extname, join, normalize } from 'node:path';
import { makeWorld, PDF_BYTES, REPO, seedJob, workerModule } from './helpers.mjs';

const require = createRequire(import.meta.url);
let pw = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
let browser = null;
let launchError = 'playwright module not found';
if (pw) {
  try { browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); } catch (e) { launchError = String(e).slice(0, 200); }
}
mkdirSync(join(REPO, '.tmp'), { recursive: true }); // build_site.py writes only inside the repo's build areas
const scratch = mkdtempSync(join(REPO, '.tmp', 'gj_g76_'));
let server = null;
after(async () => {
  if (browser) await browser.close();
  if (server) server.close();
  rmSync(scratch, { recursive: true, force: true });
});

const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png' };
const EMAIL = 'member@example.ie';

test('apply form in Chromium: guest unchanged; signed in prefilled, saved CV used, linked', async (t) => {
  assert.ok(browser, `Chromium is required: ${launchError}`);
  const site = join(scratch, 'site');
  const b = spawnSync('python3', [join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py'), '--src', SRC, '--out', site, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')], { encoding: 'utf8' });
  assert.equal(b.status, 0, b.stdout + b.stderr);
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', ACCOUNT_CV_STORE: 'r2', CV_STORAGE: 'r2',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', HOST_SITE_MAP: JSON.stringify({ '127.0.0.1': 'ie' }), RATE_APPLY_PER_10MIN: '50' });
  for (const n of [1001, 1002]) seedJob(w, { id: `ie:strat:${n}`, title: `Ecologist ${n}`, apply_email: 'jobs@acme.example' });
  const core = await workerModule('accounts/core.js');
  const at = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare("INSERT INTO accounts (id, email_norm, status, first_name, last_name, phone, origin, created_at, updated_at) VALUES ('acct:aaa', ?1, 'active', 'Maeve', 'Member', '+353 1 234 5678', 'signup', ?2, ?2)").run(EMAIL, at);
  const saved = new Uint8Array([...PDF_BYTES, ...new TextEncoder().encode('\n%saved copy')]);
  await w.env.CVS.put('accounts/acct:aaa/cv/v1.pdf', saved, {});
  w.db.sqlite.prepare("INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at) VALUES ('acct:aaa', 1, 'accounts/acct:aaa/cv/v1.pdf', ?1, ?2, 'pdf', 'application/pdf', 'upload', 'current', ?3, ?3)").run('a'.repeat(64), saved.length, at);
  const cookie = (await core.createSession(w.env, 'acct:aaa', 'ie', w.clock.now)).cookie.split(';')[0];

  let signedIn = false;
  let base = '';
  const accountReads = [];
  server = createServer(async (req, res) => {
    const url = new URL(req.url, base);
    if (/^\/(ie\/(account|jobs)|api)(\/|$)/.test(url.pathname)) {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      const headers = new Headers();
      for (const [k, v] of Object.entries(req.headers)) if (typeof v === 'string') headers.set(k, v);
      headers.set('CF-Connecting-IP', '203.0.113.77');
      if (signedIn) headers.set('Cookie', cookie);
      const r = await w.handler.fetch(new Request(url, { method: req.method, headers, body: ['GET', 'HEAD'].includes(req.method) ? undefined : Buffer.concat(chunks) }), w.env, {});
      if (/account/.test(url.pathname)) accountReads.push(r.headers.get('cache-control'));
      res.writeHead(r.status, Object.fromEntries(r.headers));
      res.end(Buffer.from(await r.arrayBuffer()));
      return;
    }
    let p = normalize(decodeURIComponent(url.pathname));
    if (p.endsWith('/')) p += 'index.html';
    const f = join(site, p);
    if (!f.startsWith(site) || !existsSync(f) || !statSync(f).isFile()) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': TYPES[extname(f)] || 'application/octet-stream' });
    res.end(readFileSync(f));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;

  const open = async (n, width = 1280) => {
    const ctx = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await ctx.newPage();
    await page.clock.setFixedTime(new Date(w.clock.now.getTime() - 60000)); // the form's render stamp uses the page clock
    await page.goto(`${base}/ie/jobs/${n}/`, { waitUntil: 'load' });
    await page.waitForLoadState('networkidle');
    return { ctx, page };
  };
  const sent = (page) => page.waitForFunction(() => /^Application received/.test(document.querySelector('[data-apply-status]').textContent), null, { timeout: 5000 });
  const shot = async (page, name) => { if (process.env.G76_SHOTS) await page.locator('#apply-form').screenshot({ path: join(process.env.G76_SHOTS, name) }); };

  await t.test('guest: empty form, no saved CV, a file is needed, stored without a link', async () => {
    const { ctx, page } = await open(1001);
    assert.equal(await page.inputValue('#ap-name'), '');
    assert.equal(await page.inputValue('#ap-email'), '');
    assert.equal(await page.locator('[name="saved_cv"], #apply-form [name="csrf"]').count(), 0);
    await shot(page, 'guest.png');
    await page.fill('#ap-name', 'Guest Person');
    await page.fill('#ap-email', 'guest@example.ie');
    await page.check('#ap-consent');
    await page.click('#apply-form [type="submit"]');
    assert.equal(await page.locator('[data-apply-err="cv"]').isVisible(), true);
    await page.setInputFiles('#ap-cv', { name: 'cv.pdf', mimeType: 'application/pdf', buffer: Buffer.from(PDF_BYTES) });
    await page.click('#apply-form [type="submit"]');
    await sent(page);
    assert.equal(w.db.q('SELECT * FROM applications').length, 1);
    assert.equal(w.db.q('SELECT * FROM application_accounts').length, 0);
    await ctx.close();
  });

  await t.test('signed in: prefilled, saved CV ticked instead of a file, sent and linked', async () => {
    signedIn = true;
    for (const width of [390, 1280]) {
      const { ctx, page } = await open(1002, width);
      await page.waitForSelector('[name="saved_cv"]');
      assert.equal(await page.inputValue('#ap-name'), 'Maeve Member');
      assert.equal(await page.inputValue('#ap-email'), EMAIL);
      assert.equal(await page.inputValue('#ap-phone'), '+353 1 234 5678');
      const box = page.getByLabel('Use my saved CV (PDF, 1 KB, uploaded 2026-11-01)');
      assert.equal(await box.isChecked(), false);
      await box.check();
      assert.equal(await page.isDisabled('#ap-cv'), true);
      await box.uncheck();
      assert.equal(await page.isDisabled('#ap-cv'), false);
      await box.check();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `no sideways scroll at ${width}`);
      await shot(page, `member_${width}.png`);
      if (width === 1280) {
        await page.check('#ap-consent');
        await page.click('#apply-form [type="submit"]');
        await sent(page);
      }
      await ctx.close();
    }
    const [a] = w.db.q("SELECT * FROM applications WHERE job_id = 'ie:strat:1002'");
    assert.equal(a.applicant_email, EMAIL);
    assert.deepEqual(w.db.q('SELECT application_id, account_id FROM application_accounts').map((x) => ({ ...x })), [{ application_id: a.id, account_id: 'acct:aaa' }]);
    const mail = w.mail.calls.filter((c) => c.payload.attachments).at(-1);
    assert.deepEqual(Buffer.from(mail.payload.attachments[0].content, 'base64'), Buffer.from(saved));
    assert.ok(accountReads.length && accountReads.every((c) => /no-store/.test(c || '')));
  });
});
