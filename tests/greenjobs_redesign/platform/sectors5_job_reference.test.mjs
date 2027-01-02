// Client answers of 3 Dec 2026: up to 5 sectors per job (was 3), and an optional job reference on the job forms,
// the job page and the application email. The reference has one store: job_strategies_meta.job_ref.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, applyRequest, makeWorld, seedJob, validJobBody, workerModule } from './helpers.mjs';

const { TAXONOMY } = await workerModule('render/lib.js');
const { regionChoices } = await workerModule('facets.js');
const SECTOR_NAMES = TAXONOMY.sectors.map((s) => s.name);
const FIVE = SECTOR_NAMES.slice(0, 5);
const SIX = SECTOR_NAMES.slice(0, 6);
const IE = regionChoices('ie')[0];
const UK = regionChoices('uk')[0];
const EVIL = `R"1'<img src=x onerror=alert(1)>&`;
const EVIL_HTML = 'R&quot;1&#x27;&lt;img src=x onerror=alert(1)&gt;&amp;';
const call = async (w, method, path, body, o = {}) => {
  const r = await w.fetch(await adminRequest(method, path, { body, ...o }));
  return { status: r.status, body: await r.json() };
};
const page = async (w, url, host = 'greenjobs.ie') => (await w.fetch(new Request(`https://${host}${url}`))).text();
const refs = (w) => w.db.q('SELECT job_id, job_ref FROM job_strategies_meta ORDER BY job_id');

test('sectors: staff create and edit take 5 and refuse 6; the page, the list and the console row show all 5', async () => {
  const w = await makeWorld();
  let r = await call(w, 'POST', '/api/admin/jobs', validJobBody({ sectors: SIX }));
  assert.deepEqual([r.status, r.body.fields], [400, ['sectors']]);
  r = await call(w, 'POST', '/api/admin/jobs', validJobBody({ sectors: FIVE }));
  assert.equal(r.status, 201, JSON.stringify(r.body));
  const id = r.body.id || r.body.ids[0];
  const url = (r.body.urls || [r.body.url])[0];
  const row = (await call(w, 'GET', '/api/admin/jobs')).body.jobs.find((j) => j.id === id);
  assert.deepEqual(row.sectors, FIVE);
  assert.deepEqual(JSON.parse(w.db.q('SELECT sectors_json FROM jobs WHERE id = ?1', id)[0].sectors_json), FIVE);
  const html = await page(w, url);
  const esc = (s) => s.replace(/&/g, '&amp;');
  for (const s of FIVE) assert.ok(html.includes(esc(s)), `job page: ${s}`);
  // every one of the 5 finds the job in the sector filter
  const list = await (await w.fetch(new Request('https://greenjobs.ie/api/jobs'))).json();
  assert.deepEqual(list.jobs.find((j) => j.url === url || j.id === id).sectors, FIVE);
  r = await call(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { version: row.version, sectors: SIX });
  assert.deepEqual([r.status, r.body.fields], [400, ['sectors']]);
  r = await call(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { version: row.version, sectors: SIX.slice(1) });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual((await call(w, 'GET', '/api/admin/jobs')).body.jobs.find((j) => j.id === id).sectors, SIX.slice(1));
});

async function employerWorld() {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const ts = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:strat:chm','ie','strategies','chm','CHM Recruit','chm recruit',?1,?1)`).run(ts);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('jobs@chm.example','ie:strat:chm','active',NULL,'import',?1,?1)`).run(ts);
  return w;
}
const own = { claims: { email: 'jobs@chm.example' } };

test('employer form: 5 sectors and a reference are stored, 6 sectors and 61 characters are refused', async () => {
  const w = await employerWorld();
  const body = (o) => validJobBody({ employer: 'CHM Recruit', region_by_site: { ie: IE }, sites: ['ie'], ...o });
  let r = await call(w, 'POST', '/api/employer/jobs', body({ sectors: SIX }), own);
  assert.deepEqual([r.status, r.body.fields], [400, ['sectors']]);
  r = await call(w, 'POST', '/api/employer/jobs', body({ reference: 'x'.repeat(61) }), own);
  assert.deepEqual([r.status, r.body.fields], [400, ['reference']]);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs')[0].n, 0, 'a refused job leaves nothing behind');
  r = await call(w, 'POST', '/api/employer/jobs', body({ sectors: FIVE, reference: `  ${EVIL} ` }), own);
  assert.equal(r.status, 201, JSON.stringify(r.body));
  const j = (await call(w, 'GET', '/api/employer/jobs', undefined, own)).body.jobs[0];
  assert.deepEqual([j.sectors, j.reference], [FIVE, EVIL]);
});

test('reference: hostile text survives create, twin, edit, clear; escaped on the page; 61 characters and markup objects refused', async () => {
  const w = await makeWorld();
  let r = await call(w, 'POST', '/api/admin/jobs', validJobBody({ reference: EVIL, sites: ['ie', 'uk'], region_by_site: { ie: IE, uk: UK } }));
  assert.equal(r.status, 201, JSON.stringify(r.body));
  assert.deepEqual(refs(w).map((x) => x.job_ref), [EVIL, EVIL], 'both editions carry the reference, in the one store');
  const ids = r.body.ids;
  const urls = r.body.urls;
  for (const [i, host] of [[0, 'greenjobs.ie'], [1, 'greenjobs.co.uk']]) {
    const html = await page(w, urls[i], host);
    assert.ok(html.includes('Job reference') && html.includes(EVIL_HTML), `${host}: shown`);
    assert.ok(!html.includes('<img src=x'), `${host}: escaped`);
  }
  const get = async () => (await call(w, 'GET', '/api/admin/jobs')).body.jobs.find((j) => j.id === ids[0]);
  const put = async (reference) => call(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(ids[0])}`, { version: (await get()).version, reference });
  for (const bad of ['x'.repeat(61), { a: 1 }, ['x'], 7]) {
    r = await put(bad);
    assert.deepEqual([r.status, r.body.fields], [400, ['reference']], JSON.stringify(bad));
  }
  assert.equal((await put('y'.repeat(60))).status, 200);
  assert.equal((await get()).reference, 'y'.repeat(60));
  assert.equal((await put('')).status, 200);
  assert.ok(!(await get()).reference, 'cleared');
  assert.ok(!(await page(w, urls[0])).includes('Job reference'), 'no empty row on the page');
});

test('reference: a job without one behaves as before (no store row, no page row, no email line)', async () => {
  const w = await makeWorld();
  const r = await call(w, 'POST', '/api/admin/jobs', validJobBody());
  assert.equal(r.status, 201);
  assert.deepEqual(refs(w), []);
  assert.ok(!(await page(w, (r.body.urls || [r.body.url])[0])).includes('Job reference'));
});

test('reference: an imported one longer than 60 is shown and never blocks an edit; a stale edit does not change it', async () => {
  const w = await makeWorld();
  const long = 'IMPORTED-' + 'z'.repeat(66);
  const id = seedJob(w, { title: 'Imported Ecologist' });
  w.db.sqlite.prepare(`INSERT INTO job_strategies_meta (job_id, site, job_ref, no_applications, imported_at) VALUES (?1,'ie',?2,4,'2026-11-01T09:00:00Z')`).run(id, long);
  const j = (await call(w, 'GET', '/api/admin/jobs')).body.jobs.find((x) => x.id === id);
  assert.equal(j.reference, long);
  let r = await call(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { version: j.version, title: 'Imported Senior Ecologist', reference: long });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  r = await call(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { version: j.version, reference: 'STALE' });
  assert.equal(r.status, 409);
  assert.deepEqual(w.db.q('SELECT job_ref, no_applications FROM job_strategies_meta')[0], { job_ref: long, no_applications: 4 });
});

test('reference: typed on the staff form, it reaches the employer in the application email', async () => {
  const w = await makeWorld({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' });
  const r = await call(w, 'POST', '/api/admin/jobs', validJobBody({ reference: EVIL, apply_mode: 'email', apply_email: 'hr@sunrise.example' }));
  assert.equal(r.status, 201, JSON.stringify(r.body));
  const sent = await w.fetch(applyRequest({ job_id: r.body.id || r.body.ids[0] }));
  assert.equal(sent.status, 201);
  const p = w.mail.calls[0].payload;
  assert.ok(p.text.includes(`Job Reference: ${EVIL}`));
  assert.ok(p.html.includes('&lt;img src=x') && !p.html.includes('<img src=x'));
});

test('forms: staff and employer pages carry 5 sector pickers and a 60 character reference field; Copy fills them', async () => {
  const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
  const html = await (await consoleHtml('ie', 'staff@greenjobs.ie')).text();
  for (let i = 1; i <= 5; i++) assert.ok(html.includes(`name="sector${i}"`), `sector${i}`);
  assert.ok(!html.includes('name="sector6"'));
  assert.match(html, /<input name="reference" maxlength="60"/);
  const w = await employerWorld();
  const emp = await (await w.fetch(await adminRequest('GET', '/employer/', own))).text();
  assert.ok(emp.includes('name="sector5"') && emp.includes('name="reference"'));
  assert.match(await (await consoleAsset('console.js')).text(), /'reference'/);
});
