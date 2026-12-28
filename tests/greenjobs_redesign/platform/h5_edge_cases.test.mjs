// Edge-case run H5 (28 Dec 2026): regressions for the defects it found, through the real Worker routes + SQLite.
// Each test failed on 602f9f78 before the fix. Synthetic people and companies only.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { crc32, deflateSync } from 'node:zlib';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { regionChoices } = await workerModule('facets.js');
const { publicPath } = await workerModule('routes/admin.js');
const IE_REGION = regionChoices('ie')[0];
const UK_REGION = regionChoices('uk')[0];
const T0 = '2026-11-01T09:00:00Z';

const world = () => makeWorld({
  ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', EMPLOYER_POSTING_ENABLED: '1',
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access',
});
const at = (w) => ({ signOpts: { nowMs: w.clock.now.getTime() } });
const send = async (w, method, path, body, o = {}) => {
  const r = await w.fetch(await adminRequest(method, path, { body, ...at(w), ...o }));
  return { status: r.status, j: await r.json() };
};
const FIELDS = { company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: 'ciara@tidal-power.example', phone: '+353 (21) 123-4567' };
const company = async (w, o = {}, host = undefined) => {
  const r = await send(w, 'POST', '/api/admin/accounts/create-company', { ...FIELDS, job_credits: 3, ticket: 'GJ-901', ...o }, { host });
  assert.equal(r.status, 201, JSON.stringify(r.j));
  return r.j.employer_id;
};
const disable = async (w, id, host = undefined) => assert.equal((await send(w, 'POST', `/api/admin/companies/${id}/disable`, {}, { host })).status, 200);
const postJob = async (w, o = {}) => {
  const r = await send(w, 'POST', '/api/admin/jobs', validJobBody({ employer: 'Tidal Power Ltd', region: IE_REGION, ...o }));
  assert.equal(r.status, 201, JSON.stringify(r.j));
  return r.j;
};
const job = (w, id) => w.db.q('SELECT status, version, title, employer_id FROM jobs WHERE id = ?1', id)[0];
const put = (w, id, body, o = {}) => send(w, 'PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { version: job(w, id).version, ...body }, o);
const page = async (w, id) => {
  const r = await w.fetch(new Request(`https://greenjobs.${id.startsWith('ie:') ? 'ie' : 'co.uk'}${publicPath(id)}`));
  return { status: r.status, html: await r.text() };
};

// ------------------------------------------------------------------ 1. a disabled company's job

test('1: an edit never puts a disabled company\'s job live (reopen, draft to live, re-save); closing and drafting still work', async () => {
  const w = await world();
  const emp = await company(w);
  const { id } = await postJob(w);
  await disable(w, emp);
  assert.equal(job(w, id).status, 'closed');
  const r = await put(w, id, { status: 'live' });
  assert.equal(r.status, 409, 'reopen refused');
  assert.deepEqual(r.j, { error: 'company_disabled', employer_id: emp }, 'the same answer as a new job');
  assert.equal(job(w, id).status, 'closed');
  assert.notEqual((await page(w, id)).status, 200);
  // a closed job keeps its other fields editable; drafting it works; draft to live is refused again
  assert.equal((await put(w, id, { title: 'Closed, new title' })).status, 200);
  assert.equal(job(w, id).status, 'closed');
  assert.equal((await put(w, id, { status: 'draft' })).status, 200);
  assert.equal((await put(w, id, { title: 'Draft, new title' })).status, 200);
  assert.equal((await put(w, id, { status: 'live' })).status, 409);
  assert.equal(job(w, id).status, 'draft');
  // a job that is live although the company is disabled (feed import): an edit that leaves it live is refused, drafting and closing work
  w.db.sqlite.prepare("UPDATE jobs SET status = 'live' WHERE id = ?1").run(id);
  assert.equal((await put(w, id, { title: 'Still live' })).status, 409);
  assert.equal((await put(w, id, { status: 'draft' })).status, 200);
  w.db.sqlite.prepare("UPDATE jobs SET status = 'live' WHERE id = ?1").run(id);
  assert.equal((await send(w, 'POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`, {})).status, 200);
  assert.equal(job(w, id).status, 'closed');
  // enabled again: the same edit is accepted
  assert.equal((await send(w, 'POST', `/api/admin/companies/${emp}/enable`, { reopen: false })).status, 200);
  assert.equal((await put(w, id, { status: 'live' })).status, 200);
  assert.equal((await page(w, id)).status, 200);
});

test('1: moving a live job to a disabled company is refused', async () => {
  const w = await world();
  const emp = await company(w);
  await disable(w, emp);
  const { id } = await postJob(w, { employer: 'Harbour Wind Ltd' });
  const before = job(w, id);
  const r = await put(w, id, { employer: 'Tidal Power Ltd' });
  assert.equal(r.status, 409);
  assert.equal(r.j.employer_id, emp);
  assert.deepEqual(job(w, id), before);
});

test('1: a cross-posted copy whose own company is disabled stays off the board; the edited job is saved', async () => {
  const w = await world();
  const ukEmp = await company(w, {}, 'greenjobs.co.uk');
  await company(w, { contact_email: 'ciara.ie@tidal-power.example' });
  const { ids: [ie, uk] } = await postJob(w, { region: undefined, workplace: 'office', sites: ['ie', 'uk'], region_by_site: { ie: IE_REGION, uk: UK_REGION } });
  assert.equal(job(w, uk).employer_id, ukEmp);
  await disable(w, ukEmp, 'greenjobs.co.uk');
  const r = await put(w, ie, { title: 'Lead Tidal Engineer', status: 'live' });
  assert.equal(r.status, 200, JSON.stringify(r.j));
  assert.equal(r.j.urls.length, 1, 'no link to a copy that is not public');
  assert.equal(job(w, ie).title, 'Lead Tidal Engineer');
  assert.equal(job(w, uk).status, 'closed');
  assert.notEqual((await page(w, uk)).status, 200);
});

test('1: the other staff routes to a live job (employer page, sector review) refuse a disabled company', async () => {
  const w = await world();
  const emp = await company(w);
  await disable(w, emp);
  const r = await send(w, 'POST', '/api/employer/jobs', validJobBody({ employer: undefined, employer_id: emp }));
  assert.deepEqual([r.status, r.j.error], [409, 'company_disabled']);
  w.db.sqlite.prepare(`INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, sectors_json, description, apply_mode, status, created_by, created_at, updated_at)
    VALUES ('ie:gaia:102', 'ie', 'feed', 'gaia:102', ?1, 'Senior Ecologist', 'Cork', '[]', 'Lead habitat and species surveys.', 'email', 'draft', 'feed', ?2, ?2)`).run(emp, T0);
  w.db.sqlite.prepare(`INSERT INTO job_review (job_id, site, reason, suggested_json, confidence, hold, status, created_at, updated_at)
    VALUES ('ie:gaia:102', 'ie', 'low confidence', '["Water & flood"]', 0.4, 1, 'queued', ?1, ?1)`).run(T0);
  const v = await send(w, 'POST', '/api/admin/review/ie:gaia:102/approve', {});
  assert.deepEqual([v.status, v.j.error], [409, 'company_disabled']);
  assert.equal(job(w, 'ie:gaia:102').status, 'draft');
  assert.equal(w.db.q("SELECT status FROM job_review WHERE job_id = 'ie:gaia:102'")[0].status, 'queued');
});

// ------------------------------------------------------------------ 3. two staff edit one company

test('3: a company save with an out-of-date updated_at is refused (409) and writes nothing; without one it works as before', async () => {
  const w = await world();
  const id = await company(w);
  const loaded = (await send(w, 'GET', '/api/admin/companies?q=tidal')).j.companies[0];
  assert.ok(loaded.updated_at, 'the list gives the value the form sends back');
  const save = (o, x = {}) => send(w, 'PUT', `/api/admin/companies/${id}`, { ...FIELDS, ...o }, x);
  // both opened the form at the same moment, both save within the same second
  const a = await save({ contact_name: 'Aoife Byrne', updated_at: loaded.updated_at });
  assert.equal(a.status, 200, JSON.stringify(a.j));
  assert.notEqual(a.j.company.updated_at, loaded.updated_at);
  const idem = crypto.randomUUID();
  const b = await save({ company_name: 'Tidal Power Group', phone: '021 765 4321', updated_at: loaded.updated_at }, { idem });
  assert.equal(b.status, 409);
  assert.equal(b.j.error, 'stale_version');
  assert.deepEqual({ ...w.db.q('SELECT name, contact_name, phone FROM employers WHERE id = ?1', id)[0] }, { name: 'Tidal Power Ltd', contact_name: 'Aoife Byrne', phone: FIELDS.phone });
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_dedupe_keys WHERE key = 'tidal power group'")[0].n, 0, 'the refused name is not claimed');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.edit'")[0].n, 1);
  // after a reload the change goes in; saving what is already stored is never an error
  const c = await save({ contact_name: 'Aoife Byrne', phone: '021 765 4321', updated_at: a.j.company.updated_at });
  assert.deepEqual(c.j.changed, ['phone']);
  const same = await save({ contact_name: 'Aoife Byrne', phone: '021 765 4321', updated_at: loaded.updated_at });
  assert.deepEqual([same.status, same.j.changed], [200, []]);
  // no value sent: as before
  assert.equal((await save({ contact_name: 'Ciara Walsh', phone: '021 765 4321' })).status, 200);
});

test('3: two saves in flight at once with the same loaded value: one is saved, one is refused', async () => {
  const w = await world();
  const id = await company(w);
  const { updated_at } = (await send(w, 'GET', '/api/admin/companies?q=tidal')).j.companies[0];
  const rs = await Promise.all(['Aoife Byrne', 'Brian Daly'].map((contact_name) => send(w, 'PUT', `/api/admin/companies/${id}`, { ...FIELDS, contact_name, updated_at })));
  assert.deepEqual(rs.map((r) => r.status).sort(), [200, 409]);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.edit'")[0].n, 1);
});

// ------------------------------------------------------------------ 4. small ones

function chunk(type, data) {
  const body = Buffer.concat([Buffer.from(type, 'latin1'), data]);
  const b = Buffer.alloc(8 + data.length + 4);
  b.writeUInt32BE(data.length, 0);
  body.copy(b, 4);
  b.writeUInt32BE(crc32(body), 8 + data.length);
  return b;
}
/** A real, decodable greyscale PNG. */
function realPng(w, h) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8;
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr),
    chunk('tEXt', Buffer.from('Comment\0made for a test', 'latin1')), chunk('IDAT', deflateSync(Buffer.alloc((w + 1) * h))), chunk('IEND', Buffer.alloc(0))]);
}

test('4: a PNG without its end chunk is refused; whole files, also with bytes after the end, are stored', async () => {
  const w = await world();
  const id = await company(w);
  const logo = (bytes) => send(w, 'POST', `/api/admin/employers/${id}/logo`, { image_b64: Buffer.from(bytes).toString('base64') });
  const whole = realPng(200, 80);
  for (const n of [40, whole.length - 13, whole.length - 1]) {
    const r = await logo(whole.subarray(0, n));
    assert.deepEqual([r.status, r.j.error], [400, 'unsupported_image'], `first ${n} bytes`);
  }
  assert.equal(w.db.q('SELECT logo_key FROM employers WHERE id = ?1', id)[0].logo_key, null);
  assert.equal((await logo(whole)).status, 200);
  assert.equal((await logo(Buffer.concat([realPng(64, 64), Buffer.from('trailing')]))).status, 200);
  const { sniffImage } = await workerModule('routes/logos.js');
  const huge = new Uint8Array(whole);
  huge.set([0xff, 0xff, 0xff, 0xff], 33); // a chunk length past the end of the file
  assert.equal(sniffImage(huge), null);
});

test('4: a salary of 0 to 0 shows as no salary on the public page, in the list and in the search data', async () => {
  const w = await world();
  const { id } = await postJob(w, { sal_text: undefined, sal_min: 0, sal_max: 0 });
  const p = await page(w, id);
  assert.equal(p.status, 200);
  const shown = (html) => html.replace(/ placeholder="[^"]*"/g, ''); // the salary filter's empty boxes hint "€0"
  assert.doesNotMatch(shown(p.html), /€0/);
  assert.doesNotMatch(p.html, /baseSalary/);
  const list = await (await w.fetch(new Request('https://greenjobs.ie/ie/jobs/'))).text();
  assert.doesNotMatch(shown(list), /€0/);
  assert.equal(w.db.q('SELECT salary_display FROM job_facets WHERE job_id = ?1', id)[0].salary_display, null);
  const { salaryLabel } = await workerModule('render/lib.js');
  assert.equal(salaryLabel({ sal_min: 0, sal_max: 0, cur: 'EUR' }), '');
  assert.equal(salaryLabel({ sal_min: 0, sal_max: null, cur: 'EUR' }), '');
  assert.notEqual(salaryLabel({ sal_min: 0, sal_max: 30000, cur: 'EUR' }), '', 'a real upper figure still shows');
});

test('4: a description with markup but no words is refused through the API; an unchanged stored one never blocks an edit', async () => {
  const w = await world();
  const make = (description) => send(w, 'POST', '/api/admin/jobs', validJobBody({ region: IE_REGION, description }));
  for (const d of ['<p>&nbsp;</p><p><br></p><p></p>', '<!--gje--><p><strong> </strong></p><p>&#160;</p>', '<script>var words = "none of these show";</script><p></p>', '. . . . . . . . . . . . . . . .']) {
    const r = await make(d);
    assert.deepEqual([r.status, r.j.fields], [400, ['description']], d);
  }
  assert.equal((await make('<p>Lead wind projects across Munster.</p>')).status, 201);
  assert.equal((await make('Инженер по ветроэнергетике, Корк')).status, 201, 'words in any alphabet');
  const { id } = await postJob(w);
  const blank = '<p>&nbsp;</p><p><br></p><p></p>';
  w.db.sqlite.prepare('UPDATE jobs SET description = ?2 WHERE id = ?1').run(id, blank);
  assert.equal((await put(w, id, { title: 'New title only' })).status, 200);
  assert.equal((await put(w, id, { status: 'draft', description: blank })).status, 200, 'the console always sends the stored text back');
  assert.equal((await put(w, id, { description: '<p>&nbsp;</p><p><br></p><p>&nbsp;</p>' })).status, 400);
});

test('4: a salary that is not a number (spaces, true, a list) is refused through the API', async () => {
  const w = await world();
  for (const k of ['sal_min', 'sal_max']) {
    for (const v of ['   ', '\t', true, false, [], [5], {}]) {
      const r = await send(w, 'POST', '/api/admin/jobs', validJobBody({ region: IE_REGION, [k]: v }));
      assert.deepEqual([r.status, r.j.fields], [400, [k]], `${k} = ${JSON.stringify(v)}`);
    }
  }
  for (const v of [30000, '30000', '', null]) {
    assert.equal((await send(w, 'POST', '/api/admin/jobs', validJobBody({ region: IE_REGION, sal_min: v }))).status, 201, `sal_min = ${JSON.stringify(v)}`);
  }
});

test('4: Word tags (o:p, w:, v:, st1:) in a description are dropped, their words stay', async () => {
  const w = await world();
  const { id } = await postJob(w, { description: '<p class="MsoNormal">Lead wind projects<o:p></o:p></p><p><o:p>Word text pasted here</o:p> in <st1:place w:st="on">Cork</st1:place>.</p>' });
  const p = await page(w, id);
  assert.equal(p.status, 200);
  assert.doesNotMatch(p.html, /o:p|st1:/);
  assert.match(p.html, /<p>Word text pasted here in Cork\.<\/p>/);
  // only Word tags, no other markup
  const b = await postJob(w, { description: '<o:p>Word text pasted here, alone</o:p>' });
  assert.doesNotMatch((await page(w, b.id)).html, /o:p/);
  const { sanitiseHtml } = await workerModule('render/sanitise.js');
  assert.match(sanitiseHtml('<p>Ratio <a:b> and <http://x.example> stay</p>', 'https://greenjobs.ie/'), /&lt;a:b> and &lt;http:\/\/x\.example> stay/, 'any other text with a colon is still text');
});
