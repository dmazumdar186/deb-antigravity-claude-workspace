// Acceptance journey (operator QA 10-11 Dec 2026): staff create a company, find it, rename it, disable it, enable it,
// in real Chromium, on the REAL pages talking to the REAL Worker (makeWorld: Worker code + SQLite with the migrations).
// Nothing is stubbed between page and server: every browser request, with its path exactly as the browser sent it
// (ids percent-encoded), goes into the Worker. The 10 Dec release shipped Edit / Disable answering "company not found"
// because the earlier browser check stubbed the API and the API tests typed the path by hand.
// NOT skippable: without Chromium this test fails (a skipped acceptance gate is a missing gate).
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { makeWorld, signToken } from './helpers.mjs';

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
after(async () => { if (browser) await browser.close(); });

async function start() {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', EMPLOYER_POSTING_ENABLED: '1',
    ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access',
  });
  const server = createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', async () => {
      try {
        const headers = new Headers();
        for (const [k, v] of Object.entries(req.headers)) if (!['host', 'connection', 'content-length', 'origin'].includes(k)) headers.set(k, String(v));
        headers.set('Cf-Access-Jwt-Assertion', await signToken({}, { nowMs: w.clock.now.getTime() }));
        headers.set('CF-Connecting-IP', '198.51.100.7');
        if (req.method !== 'GET') headers.set('Origin', 'https://greenjobs.ie');
        // req.url is the raw path the browser sent: percent-encoding kept
        const out = await w.fetch(new Request('https://greenjobs.ie' + req.url, { method: req.method, headers, body: req.method === 'GET' ? undefined : Buffer.concat(chunks) }));
        const h = {};
        for (const [k, v] of out.headers) if (!/^(content-security-policy|strict-transport-security|content-encoding|content-length)$/i.test(k)) h[k] = v;
        res.writeHead(out.status, h);
        res.end(Buffer.from(await out.arrayBuffer()));
      } catch (e) { res.writeHead(599); res.end(String(e)); }
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { w, server, base: 'http://127.0.0.1:' + server.address().port };
}

const MACHINE = /dry_run|dry run|[a-z]+_[a-z]+|\bie:gj:|undefined|null|\[object/; // words no member of staff should read in a result line
const row = (page, name) => page.locator('#rows tr', { hasText: name });
const buttons = (page, name) => row(page, name).locator('button').allTextContents();

test('staff journey in a real browser: create a company, find it, rename it, disable it, enable it', async () => {
  assert.ok(browser, 'Chromium is required for this acceptance test: ' + launchError);
  const { w, server, base } = await start();
  const page = await browser.newPage();
  const native = [];
  page.on('dialog', (d) => { native.push(d.message()); d.dismiss(); }); // a browser "site says" box is a defect
  const failed = [];
  page.on('response', (r) => { if (r.status() >= 400) failed.push(r.request().method() + ' ' + new URL(r.url()).pathname + ' ' + r.status()); });
  try {
    // 1. create
    await page.goto(base + '/admin/accounts');
    const f = page.locator('#create-company form');
    await f.locator('[name=company_name]').fill('Harbour Wind 1');
    await f.locator('[name=website]').fill('https://harbour-wind.example');
    await f.locator('[name=contact_name]').fill('Test Person');
    await f.locator('[name=contact_email]').fill('contact@harbour-wind.example');
    await f.locator('[name=phone]').fill('+353211234567');
    await f.locator('[name=job_credits]').fill('8');
    await f.locator('[name=ticket]').fill('QA-TEST-1211');
    await f.locator('button[type=submit]').click();
    await page.waitForFunction(() => /created/i.test(document.querySelector('#company-result').textContent), null, { timeout: 10000 });
    const created = await page.textContent('#company-result');
    assert.match(created, /^Harbour Wind 1 has been created with 8 job credits\./);
    assert.doesNotMatch(created, MACHINE, 'create result reads as plain words: ' + created);
    assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name = 'Harbour Wind 1'")[0].n, 1);

    // 2. find
    await page.goto(base + '/admin/companies');
    await page.fill('#find [name=q]', 'harbour');
    await page.click('#find button[type=submit]');
    await row(page, 'Harbour Wind 1').waitFor({ timeout: 10000 });
    assert.deepEqual(await buttons(page, 'Harbour Wind 1'), ['Edit', 'Disable company']);
    assert.match(await row(page, 'Harbour Wind 1').innerText(), /Active/);

    // 3. rename
    await row(page, 'Harbour Wind 1').locator('button', { hasText: 'Edit' }).click();
    await page.locator('#edit [name=company_name]').fill('Harbour Wind 2');
    await page.click('#edit button[type=submit]');
    await row(page, 'Harbour Wind 2').waitFor({ timeout: 10000 });
    const saved = await page.textContent('#result');
    assert.match(saved, /^Saved\. Changed for Harbour Wind 2: /);
    assert.doesNotMatch(saved, MACHINE, 'save result reads as plain words: ' + saved);
    assert.equal(await page.locator('#edit-section').isHidden(), true);
    assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name = 'Harbour Wind 2'")[0].n, 1);
    assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name = 'Harbour Wind 1'")[0].n, 0);

    // 4. disable: an in-page popup, then the row stays, marked Disabled, with Edit and Enable only
    await row(page, 'Harbour Wind 2').locator('button', { hasText: 'Disable company' }).click();
    await page.locator('dialog#ask[open]').waitFor({ timeout: 5000 });
    assert.match(await page.textContent('#ask-title'), /^Disable Harbour Wind 2\?$/);
    assert.doesNotMatch(await page.textContent('#ask-text'), /\(s\)/);
    if (process.env.GJ_SHOT) await page.screenshot({ path: process.env.GJ_SHOT });
    await page.click('#ask-cancel');
    assert.deepEqual(await buttons(page, 'Harbour Wind 2'), ['Edit', 'Disable company'], 'Cancel changes nothing');
    await row(page, 'Harbour Wind 2').locator('button', { hasText: 'Disable company' }).click();
    await page.click('#ask-ok');
    await row(page, 'Harbour Wind 2').locator('button', { hasText: 'Enable' }).waitFor({ timeout: 10000 });
    assert.deepEqual(await buttons(page, 'Harbour Wind 2'), ['Edit', 'Enable']);
    assert.match(await row(page, 'Harbour Wind 2').innerText(), /Disabled/);
    const disabled = await page.textContent('#result');
    assert.match(disabled, /^Harbour Wind 2 is now disabled\./);
    assert.doesNotMatch(disabled, MACHINE, 'disable result reads as plain words: ' + disabled);

    // 5. still there after a fresh page load and search; Edit still works while disabled
    await page.reload();
    await page.fill('#find [name=q]', 'harbour');
    await page.click('#find button[type=submit]');
    await row(page, 'Harbour Wind 2').waitFor({ timeout: 10000 });
    assert.deepEqual(await buttons(page, 'Harbour Wind 2'), ['Edit', 'Enable']);

    // 6. enable
    await row(page, 'Harbour Wind 2').locator('button', { hasText: 'Enable' }).click();
    await page.click('#enable button[type=submit]');
    await row(page, 'Harbour Wind 2').locator('button', { hasText: 'Disable company' }).waitFor({ timeout: 10000 });
    assert.match(await row(page, 'Harbour Wind 2').innerText(), /Active/);
    const enabled = await page.textContent('#result');
    assert.match(enabled, /^The company is enabled and can post jobs again\./);
    assert.doesNotMatch(enabled, MACHINE, 'enable result reads as plain words: ' + enabled);

    assert.deepEqual(native, [], 'no browser "site says" boxes');
    assert.deepEqual(failed, [], 'no request in the journey was refused');
  } finally {
    await page.close();
    server.close();
  }
});
