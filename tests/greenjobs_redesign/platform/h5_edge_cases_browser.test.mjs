// Edge-case run H5 (28 Dec 2026), the parts only a browser shows: a double click on Save, two staff editing one
// company, an empty logo file. Real Chromium on the real pages talking to the real Worker (as companies_journey_browser).
// NOT skippable: without Chromium these fail. Synthetic people and companies only.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { makeWorld, signToken, workerModule } from './helpers.mjs';

const { regionChoices } = await workerModule('facets.js');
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
  assert.ok(browser, 'Chromium is required for this test: ' + launchError);
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', EMPLOYER_POSTING_ENABLED: '1',
    ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access',
  });
  const net = { delay: 0, dropAnswer: false }; // dropAnswer: the Worker does the write, the browser never hears back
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
        const out = await w.fetch(new Request('https://greenjobs.ie' + req.url, { method: req.method, headers, body: req.method === 'GET' ? undefined : Buffer.concat(chunks) }));
        if (req.method !== 'GET') {
          if (net.dropAnswer) { req.socket.destroy(); return; }
          if (net.delay) await new Promise((r) => setTimeout(r, net.delay));
        }
        const h = {};
        for (const [k, v] of out.headers) if (!/^(content-security-policy|strict-transport-security|content-encoding|content-length)$/i.test(k)) h[k] = v;
        res.writeHead(out.status, h);
        res.end(Buffer.from(await out.arrayBuffer()));
      } catch (e) { res.writeHead(599); res.end(String(e)); }
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { w, net, server, base: 'http://127.0.0.1:' + server.address().port };
}

const jobs = (w, title) => w.db.q('SELECT id FROM jobs WHERE title = ?1', title).length;
async function fillJob(page, title) {
  const f = page.locator('#job-form');
  await f.locator('[name=title]').fill(title);
  await f.locator('[name=employer]').fill('Harbour Wind Ltd');
  await f.locator('[name=location]').fill('Cork');
  await page.click('#desc-editor');
  await page.keyboard.type('Lead wind projects across Munster.');
  await f.locator('[name=closing]').fill('2026-12-15');
  await f.locator('[name=apply_email]').fill('jobs@harbour-wind.example');
  await f.locator('[name=sector1]').selectOption({ index: 1 });
  await f.locator('[name=region_ie]').selectOption(regionChoices('ie')[0]);
  for (const k of ['job_type', 'workplace']) await f.locator(`[name=${k}]`).selectOption({ index: 1 });
}
const said = (page, re) => page.waitForFunction((s) => new RegExp(s).test(document.querySelector('#msg').textContent), re.source);

test('2: a double click on Save posts the job once; Save works again after a refusal and for the next job', async () => {
  const { w, net, server, base } = await start();
  const page = await browser.newPage();
  const posts = [];
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/api/admin/jobs')) posts.push(r.headers()['idempotency-key']); });
  try {
    await page.goto(base + '/admin/');
    await fillJob(page, 'Wind Engineer');
    net.delay = 300;
    const go = page.locator('#job-form button[type=submit]');
    await go.dblclick();
    await page.evaluate(() => document.querySelector('#job-form').requestSubmit()); // Enter in a field while the save is in flight
    const off = await go.isDisabled();
    await said(page, /^Saved/);
    await page.waitForTimeout(500);
    assert.equal(jobs(w, 'Wind Engineer'), 1);
    assert.equal(posts.length, 1);
    assert.equal(off, true, 'Save is off while the save is in flight');
    assert.equal(await go.isDisabled(), false);
    // a refused save turns the button on again, and the corrected one goes in
    net.delay = 0;
    await fillJob(page, 'Solar Engineer');
    await page.locator('#job-form [name=closing]').fill('2026-01-01');
    await go.click();
    await said(page, /^(?!Saved)./);
    assert.equal(await go.isDisabled(), false);
    await page.locator('#job-form [name=closing]').fill('2026-12-15');
    await go.click();
    await said(page, /^Saved/);
    assert.equal(jobs(w, 'Solar Engineer'), 1);
    // the same job again on purpose is still two jobs
    await fillJob(page, 'Solar Engineer');
    await go.click();
    await page.waitForFunction(() => document.querySelector('#job-form [name=title]').value === '');
    assert.equal(jobs(w, 'Solar Engineer'), 2);
  } finally { await page.close(); server.close(); }
});

test('2: the answer to a save is lost: the page says so, and pressing Save again does not post a second job', async () => {
  const { w, net, server, base } = await start();
  const page = await browser.newPage();
  try {
    await page.goto(base + '/admin/');
    await fillJob(page, 'Wind Engineer');
    net.dropAnswer = true;
    const go = page.locator('#job-form button[type=submit]');
    await go.click();
    await said(page, /^Not confirmed: no answer came back from the site/);
    net.dropAnswer = false; // (Chromium itself repeats a request whose connection was reset, with the same key)
    assert.equal(jobs(w, 'Wind Engineer'), 1, 'the server had saved it');
    assert.equal(await go.isDisabled(), false);
    await go.click();
    await said(page, /^Saved/);
    assert.equal(jobs(w, 'Wind Engineer'), 1);
  } finally { await page.close(); server.close(); }
});

async function createCompany(page, base, logo) {
  await page.goto(base + '/admin/accounts');
  const f = page.locator('#create-company form');
  for (const [k, v] of Object.entries({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: 'ciara@tidal-power.example', phone: '+353211234567', job_credits: '3', ticket: 'GJ-901' })) {
    await f.locator(`[name=${k}]`).fill(v);
  }
  if (logo) await page.locator('#create-company input[name=logo]').setInputFiles(logo);
  await f.locator('button').first().click();
  await page.waitForFunction(() => /Tidal Power/.test(document.querySelector('#company-result').textContent));
}

test('3: two staff edit one company: the later save is refused with a plain message and the first one stays', async () => {
  const { w, server, base } = await start();
  const [one, two] = [await browser.newPage(), await browser.newPage()];
  try {
    await createCompany(one, base);
    for (const p of [one, two]) {
      await p.goto(base + '/admin/companies');
      await p.locator('#rows tr', { hasText: 'Tidal Power Ltd' }).getByRole('button', { name: 'Edit' }).click();
    }
    const save = async (p, field, value) => {
      await p.locator(`#edit [name=${field}]`).fill(value);
      await p.locator('#edit button[type=submit]').click();
      await p.waitForFunction(() => document.querySelector('#result').textContent !== '');
      return p.locator('#result').textContent();
    };
    assert.match(await save(one, 'contact_name', 'Aoife Byrne'), /^Saved/);
    assert.equal(await save(two, 'phone', '+353217654321'), 'Not done: someone else changed this company after you opened it. Note your changes, reload the page and enter them again');
    assert.equal(await two.locator('#edit-section').isVisible(), true, 'what was typed stays on screen');
    assert.deepEqual({ ...w.db.q("SELECT contact_name, phone FROM employers WHERE name = 'Tidal Power Ltd'")[0] }, { contact_name: 'Aoife Byrne', phone: '+353211234567' });
    await two.reload();
    await two.locator('#rows tr', { hasText: 'Tidal Power Ltd' }).getByRole('button', { name: 'Edit' }).click();
    assert.match(await save(two, 'phone', '+353217654321'), /^Saved/);
    assert.deepEqual({ ...w.db.q("SELECT contact_name, phone FROM employers WHERE name = 'Tidal Power Ltd'")[0] }, { contact_name: 'Aoife Byrne', phone: '+353217654321' });
  } finally { await one.close(); await two.close(); server.close(); }
});

test('4: an empty logo file on the Create company form is named as the problem; no file says nothing', async () => {
  for (const [logo, want] of [[{ name: 'logo.png', mimeType: 'image/png', buffer: Buffer.alloc(0) }, 'Logo not saved: the file is empty.'], [null, '']]) {
    const { server, base } = await start();
    const page = await browser.newPage();
    try {
      await createCompany(page, base, logo);
      await page.waitForFunction(() => !document.querySelector('#create-company form button').disabled);
      assert.equal(await page.locator('#company-logo-result').textContent(), want);
    } finally { await page.close(); server.close(); }
  }
});
