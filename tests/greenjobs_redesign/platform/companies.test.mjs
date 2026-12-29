// Staff "Companies" (operator 10 Dec 2026, accounts/companies.js + migration 0020): the job-posting company picker lists
// a staff-created company with 0 jobs; Edit company uses the Create company checks and duplicate rule; Disable closes
// live jobs and stops posting; Enable reopens posting and, when asked, ONLY the jobs the disable closed that have not
// expired. Fixtures mirror create_company.test.mjs. Synthetic people and companies only.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { adminRequest, makeWorld, validJobBody, workerModule, MIGRATIONS_DIR, SCHEMA_PATH } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const T0 = '2026-11-01T09:00:00Z';
const CONTACT = 'ciara@tidal-power.example';

async function world(env = {}) {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC, ...env,
  });
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, website, created_at, updated_at)
    VALUES (?1, ?2, 'strategies', ?3, ?4, ?5, ?6, ?7, ?7)`).run('ie:strat:500', 'ie', '500', 'Acme Ecology Ltd', 'acme ecology', 'https://www.acme-ecology.example/about', T0);
  w.db.sqlite.prepare(`INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES ('ie', 'name', 'acme ecology', 'ie:strat:500', ?1), ('ie', 'domain', 'acme-ecology.example', 'ie:strat:500', ?1)`).run(T0);
  return w;
}

const companyBody = (o = {}) => ({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: CONTACT, phone: '+353 (21) 123-4567', job_credits: 3, ticket: 'GJ-901', ...o });
const createCompany = async (w, b = {}, o = {}) => (await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { body: companyBody(b), ...o }))).json();
const editBody = (o = {}) => ({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: CONTACT, phone: '+353 (21) 123-4567', ...o });
const edit = async (w, id, b = {}, o = {}) => w.fetch(await adminRequest('PUT', `/api/admin/companies/${id}`, { body: editBody(b), ...o }));
const at = (w) => ({ signOpts: { nowMs: w.clock.now.getTime() } }); // tokens signed at the world's clock (w.advance)
const act = async (w, id, what, body = {}, o = {}) => w.fetch(await adminRequest('POST', `/api/admin/companies/${id}/${what}`, { body, ...at(w), ...o }));
const get = async (w, path, o = {}) => w.fetch(await adminRequest('GET', path, { ...at(w), ...o }));
const n = (w, sql, ...p) => w.db.q(sql, ...p)[0].n;

function addJob(w, employerId, id, o = {}) {
  w.db.sqlite.prepare(`INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, job_type, sectors_json, description,
      apply_mode, status, posted_at, closing_at, closed_at, created_by, created_at, updated_at)
    VALUES (?1, 'ie', 'console', ?2, ?3, ?4, 'Cork', 'Permanent', '["Wind"]', 'Lead onshore wind projects across Munster. Plenty of detail.',
      'email', ?5, ?6, ?7, ?8, 'staff@greenjobs.ie', ?6, ?6)`)
    .run(id, id, employerId, o.title || 'Wind Engineer', o.status || 'live', T0, o.closing_at ?? '2026-12-31', o.closed_at ?? null);
  return id;
}

test('picker: a staff-created company with 0 jobs is offered and a job can be posted for it by picking it', async () => {
  const w = await world();
  const c = await createCompany(w);
  const r = await get(w, '/api/admin/employers?q=tidal');
  assert.equal(r.status, 200);
  assert.deepEqual((await r.json()).employers, [{ name: 'Tidal Power Ltd', jobs: 0 }]);
  // an imported employer without jobs is still not offered (picker = staff-created companies + employers with jobs)
  assert.deepEqual((await (await get(w, '/api/admin/employers?q=acme')).json()).employers, []);
  // picking the name posts to THAT company (no second employer row)
  const p = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd' }) }));
  assert.equal(p.status, 201, await p.clone().text());
  const job = await p.json();
  assert.equal(w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', job.id)[0].employer_id, c.employer_id);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE name_norm = 'tidal power'"), 1);
  assert.deepEqual((await (await get(w, '/api/admin/employers?q=tidal')).json()).employers, [{ name: 'Tidal Power Ltd', jobs: 1 }]);
  // still site-scoped: the UK board does not see the IE company
  assert.deepEqual((await (await get(w, '/api/admin/employers?q=tidal', { host: 'greenjobs.co.uk' })).json()).employers, []);
});

test('H40: a name filter finds accented names whatever the case of the query or of the stored name', async () => {
  const w = await world({ RATE_ADMIN_PER_MIN: '1000' });
  const ins = w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'console', ?2, ?3, ?4, ?5, ?5)`);
  const NAMES = { 901: 'Úna Ltd', 902: 'úna energy', 903: 'ÉIRE ÖKO ŁÓDŹ', 904: "O'Brien & Sons (100%)", 905: 'Una Plain' };
  for (const [k, name] of Object.entries(NAMES)) {
    ins.run(`ie:gj:${k}`, k, name, name.toLowerCase(), T0);
    addJob(w, `ie:gj:${k}`, `ie:gj:job${k}`, { title: `${name} role` });
  }
  const LISTS = {
    'job list, employer': ['/api/admin/jobs?employer=', (j) => j.jobs.map((x) => x.employer)],
    'job list, title': ['/api/admin/jobs?q=', (j) => j.jobs.map((x) => x.title.replace(/ role$/, ''))],
    'employer console jobs, title': ['/api/employer/jobs?q=', (j) => j.jobs.map((x) => x.employer)],
    'company typeahead': ['/api/admin/employers?q=', (j) => j.employers.map((x) => x.name)],
    'companies page': ['/api/admin/companies?q=', (j) => j.companies.map((x) => x.name)],
    'entitlements page': ['/api/admin/entitlements?q=', (j) => j.employers.map((x) => x.name)],
    'logo page': ['/api/admin/employer-logos?q=', (j) => j.employers.map((x) => x.name)],
  };
  const QUERIES = [
    ['úna', [901, 902]], ['ÚNA', [901, 902]], ['Úna L', [901]], ['ÚNA ENERGY', [902]],
    ['éire öko łódź', [903]], ['Éire Öko Łódź', [903]],
    // plain ASCII queries match as before, punctuation included
    ["o'brien & SONS", [904]], ['& s', [904]], ['una', [905]], ["ú' OR 1=1--", []],
  ];
  const wrong = [];
  for (const [label, [path, names]] of Object.entries(LISTS)) {
    for (const [q, ids] of QUERIES) {
      const r = await get(w, path + encodeURIComponent(q));
      const got = r.status === 200 ? names(await r.json()).sort() : r.status;
      const want = ids.map((k) => NAMES[k]).sort();
      if (JSON.stringify(got) !== JSON.stringify(want)) wrong.push(`${label} "${q}": ${JSON.stringify(got)}`);
    }
  }
  assert.deepEqual(wrong, []);
  // the match totals and the typeahead order (names that start with the query first) follow the same rule
  assert.equal((await (await get(w, `/api/admin/jobs?employer=${encodeURIComponent('ÚNA')}`)).json()).total, 2);
  assert.equal((await (await get(w, `/api/admin/companies?q=${encodeURIComponent('ÚNA')}`)).json()).total, 2);
  ins.run('ie:gj:906', '906', 'A Úna First', 'a úna first', T0);
  assert.equal((await (await get(w, `/api/admin/employers?q=${encodeURIComponent('úna')}`)).json()).employers.at(-1).name, 'A Úna First');
});

test('H40: an ASCII query keeps plain lower(); every listed accent at once stays inside the D1 depth limit', async () => {
  const { ACCENTED_CAPITALS, lowerSql } = await workerModule('util.js');
  assert.equal(lowerSql('e.name', "o'brien & sons"), 'lower(e.name)');
  assert.equal(lowerSql('e.name', null), 'lower(e.name)');
  const all = lowerSql('?1', ACCENTED_CAPITALS.toLowerCase());
  assert.ok(all.split('replace(').length - 1 < 90, 'D1 refuses an expression nested deeper than 100');
  const w = await world();
  assert.equal(w.db.q(`SELECT ${all} AS s`, `ABC ${ACCENTED_CAPITALS}`)[0].s, `abc ${ACCENTED_CAPITALS.toLowerCase()}`);
});

test('company list: site-scoped, paginated, name search; staff only', async () => {
  const w = await world();
  const c = await createCompany(w);
  const all = await (await get(w, '/api/admin/companies')).json();
  assert.deepEqual(all.companies.map((x) => x.name), ['Acme Ecology Ltd', 'Tidal Power Ltd']);
  assert.equal(all.total, 2);
  const t = all.companies[1];
  assert.deepEqual({ id: t.id, contact_email: t.contact_email, disabled: t.disabled, live_jobs: t.live_jobs }, { id: c.employer_id, contact_email: CONTACT, disabled: false, live_jobs: 0 });
  assert.deepEqual((await (await get(w, '/api/admin/companies?q=TIDAL')).json()).companies.map((x) => x.id), [c.employer_id]);
  assert.equal((await (await get(w, '/api/admin/companies', { host: 'greenjobs.co.uk' })).json()).total, 0);
  // 55 more companies: page 1 = 50 with next_offset, page 2 = the rest
  const ins = w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?5)`);
  for (let i = 0; i < 55; i++) ins.run(`ie:strat:${700 + i}`, String(700 + i), `Bulk Co ${String(i).padStart(2, '0')}`, `bulk co ${i}`, T0);
  const p1 = await (await get(w, '/api/admin/companies')).json();
  assert.equal(p1.companies.length, 50);
  assert.equal(p1.next_offset, 50);
  const p2 = await (await get(w, '/api/admin/companies?offset=50')).json();
  assert.equal(p2.companies.length, 7);
  assert.equal(p2.next_offset, null);
  assert.equal((await get(w, '/api/admin/companies?offset=-1')).status, 400);
  assert.equal((await get(w, `/api/admin/companies?q=${'x'.repeat(101)}`)).status, 400);
  assert.equal((await get(w, '/api/admin/companies', { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  // the page: plain DOM (no innerHTML), linked from the accounts console
  const page = await (await get(w, '/admin/companies')).text();
  assert.match(page, /<h1>Companies<\/h1>/);
  assert.match(page, /Jobs that were closed for any other reason[^<]*stay closed/);
  const js = await (await get(w, '/admin/companies.js')).text();
  assert.ok(js.includes('/api/admin/companies') && !/innerHTML/.test(js));
  assert.ok(js.includes('Also reopen the '));
  assert.match(await (await get(w, '/admin/accounts')).text(), /href="\/admin\/companies"/);
});

test('edit company: saves, audits field names only; the create checks (400) and duplicate rule (409) apply; staff only; markup refused', async () => {
  const w = await world();
  const c = await createCompany(w);
  const id = c.employer_id;
  const ok = await edit(w, id, { company_name: 'Tidal Power Group', website: 'https://tidalpower.example/', contact_name: 'Aoife Byrne', contact_email: 'Aoife@TidalPower.example', phone: '021 765 4321' });
  assert.equal(ok.status, 200, await ok.clone().text());
  const j = await ok.json();
  assert.deepEqual(j.changed.sort(), ['contact_email', 'contact_name', 'name', 'phone', 'website']);
  assert.deepEqual({ ...w.db.q('SELECT name, name_norm, website, contact_name, contact_email, phone FROM employers WHERE id = ?1', id)[0] },
    { name: 'Tidal Power Group', name_norm: 'tidal power group', website: 'https://tidalpower.example/', contact_name: 'Aoife Byrne', contact_email: 'aoife@tidalpower.example', phone: '021 765 4321' });
  const au = w.db.q("SELECT actor, detail_json FROM audit_log WHERE action = 'employer.edit' AND entity_id = ?1", id);
  assert.equal(au.length, 1);
  assert.equal(au[0].actor, 'keith@greenjobs.ie');
  assert.ok(!au[0].detail_json.includes('@'), 'no address in the audit row');
  // the new name and host are claimed: a NEW company with them is refused
  const dupCreate = await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { body: companyBody({ company_name: 'Tidal Power Group', website: 'other.example', contact_email: 'x@other.example' }) }));
  assert.equal(dupCreate.status, 409);
  // saving its own name and website again is not a duplicate of itself; nothing changed = no audit row
  const same = await edit(w, id, { company_name: 'Tidal Power Group', website: 'https://tidalpower.example/', contact_name: 'Aoife Byrne', contact_email: 'aoife@tidalpower.example', phone: '021 765 4321' });
  assert.equal(same.status, 200);
  assert.deepEqual((await same.json()).changed, []);
  // duplicate rule: another company's name, its website, and its 0019 claim -> 409 company_exists naming it
  const byName = await edit(w, id, { company_name: 'Acme Ecology' });
  assert.equal(byName.status, 409);
  assert.deepEqual(await byName.json(), { error: 'company_exists', match: 'name', employer: { id: 'ie:strat:500', name: 'Acme Ecology Ltd', website: 'https://www.acme-ecology.example/about' }, employer_id: 'ie:strat:500' });
  const byWeb = await edit(w, id, { website: 'http://www.ACME-ecology.example/jobs' });
  assert.equal(byWeb.status, 409);
  assert.equal((await byWeb.json()).match, 'domain');
  // the shared-host exemption is the same as on create: a gov.uk page is never "the same company"
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, website, created_at, updated_at)
    VALUES ('ie:strat:601', 'ie', 'strategies', '601', 'Natural Body One', 'natural body one', 'https://www.gov.uk/government/organisations/body-one', ?1, ?1)`).run(T0);
  assert.equal((await edit(w, id, { website: 'https://www.gov.uk/government/organisations/tidal' })).status, 200);
  // the create checks: every field required, no markup, each field's own rule (same 400 fields as create)
  const bad = await edit(w, id, { company_name: '<b>', website: 'not a url at all', contact_name: 'x<y', contact_email: 'nope', phone: 'call me' });
  assert.equal(bad.status, 400);
  assert.deepEqual((await bad.json()).fields.sort(), ['company_name', 'contact_email', 'contact_name', 'phone', 'website']);
  const createBad = await (await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { body: companyBody({ company_name: '<b>', website: 'not a url at all', contact_name: 'x<y', contact_email: 'nope', phone: 'call me' }) }))).json();
  assert.deepEqual(createBad.fields.filter((f) => f !== 'job_credits' && f !== 'ticket').sort(), ['company_name', 'contact_email', 'contact_name', 'phone', 'website']);
  for (const [k, v] of [['company_name', 'Tidal &lt;b&gt;'], ['company_name', 'javascript:alert(1)'], ['contact_name', 'Ciara <script>'], ['website', ''], ['phone', '   ']]) {
    const r = await edit(w, id, { [k]: v });
    assert.equal(r.status, 400, `${k}=${v}`);
    assert.deepEqual((await r.json()).fields, [k]);
  }
  const missing = await w.fetch(await adminRequest('PUT', `/api/admin/companies/${id}`, { body: { company_name: 'Only Name Ltd' } }));
  assert.deepEqual((await missing.json()).fields, ['website', 'contact_name', 'contact_email', 'phone']);
  // guards: staff only, same-origin, JSON, Idempotency-Key, this board only, unknown company
  assert.equal((await edit(w, id, {}, { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await edit(w, id, {}, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await edit(w, id, {}, { idem: null })).status, 400);
  assert.equal((await edit(w, id, {}, { contentType: 'text/plain' })).status, 415);
  assert.equal((await edit(w, id, {}, { host: 'greenjobs.co.uk' })).status, 404);
  assert.equal((await edit(w, 'ie:strat:99999')).status, 404);
  assert.deepEqual({ ...w.db.q('SELECT name, website FROM employers WHERE id = ?1', id)[0] }, { name: 'Tidal Power Ltd', website: 'https://www.gov.uk/government/organisations/tidal' }, 'only the gov.uk edit (which also restored the name) was saved');
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), 3, 'nothing created or deleted');
});

test('disable closes exactly the live jobs and stops posting; enable+reopen reopens only those not expired; re-run is a no-op', async () => {
  const w = await world();
  const c = await createCompany(w);
  const id = c.employer_id;
  const a = addJob(w, id, 'ie:gj:00000000-0000-4000-8000-00000000000a', { closing_at: '2026-12-31' });
  const b = addJob(w, id, 'ie:gj:00000000-0000-4000-8000-00000000000b', { closing_at: '2026-11-08' }); // expires before the enable
  const old = addJob(w, id, 'ie:gj:00000000-0000-4000-8000-00000000000c', { status: 'closed', closed_at: T0 }); // closed by staff earlier
  const other = addJob(w, 'ie:strat:500', 'ie:gj:00000000-0000-4000-8000-00000000000d');
  const d = await act(w, id, 'disable');
  assert.equal(d.status, 200, await d.clone().text());
  assert.deepEqual(await d.json(), { status: 'disabled', replayed: false, already_disabled: false, jobs_closed: 2 });
  const st = (jid) => w.db.q('SELECT status, closed_at FROM jobs WHERE id = ?1', jid)[0];
  assert.equal(st(a).status, 'closed');
  assert.equal(st(b).status, 'closed');
  assert.deepEqual({ ...st(old) }, { status: 'closed', closed_at: T0 }, 'an already-closed job is left alone');
  assert.equal(st(other).status, 'live', 'another company is untouched');
  assert.deepEqual(w.db.q('SELECT job_id FROM employer_disable_jobs WHERE employer_id = ?1 ORDER BY job_id', id).map((r) => r.job_id), [a, b]);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'job.close' AND entity_id IN (?1, ?2)", a, b), 2);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.disable' AND entity_id = ?1", id), 1);
  // a second disable is a no-op
  assert.deepEqual(await (await act(w, id, 'disable')).json(), { status: 'disabled', replayed: false, already_disabled: true, jobs_closed: 0 });
  // posting is blocked: staff console (409) and the picker no longer offers it
  const p = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd' }) }));
  assert.equal(p.status, 409);
  assert.equal((await p.json()).error, 'company_disabled');
  assert.deepEqual((await (await get(w, '/api/admin/employers?q=tidal')).json()).employers, []);
  const listed = (await (await get(w, '/api/admin/companies?q=tidal')).json()).companies[0];
  assert.deepEqual([listed.disabled, listed.closed_by_disable, listed.live_jobs], [true, 2, 0]);
  // the closing date of b passes while disabled
  w.advance(2 * 86400000);
  const e = await act(w, id, 'enable', { reopen: true });
  assert.equal(e.status, 200, await e.clone().text());
  assert.deepEqual(await e.json(), { status: 'enabled', replayed: false, already_enabled: false, reopen: true, reopened: 1, skipped_expired: 1, skipped_changed: 0, not_reopened: 0 });
  assert.deepEqual({ ...st(a) }, { status: 'live', closed_at: null });
  assert.equal(st(b).status, 'closed', 'expired meanwhile: stays closed');
  assert.deepEqual({ ...st(old) }, { status: 'closed', closed_at: T0 }, 'closed for another reason: stays closed');
  assert.deepEqual(w.db.q('SELECT job_id, outcome FROM employer_disable_jobs WHERE employer_id = ?1 ORDER BY job_id', id).map((r) => [r.job_id, r.outcome]), [[a, 'reopened'], [b, 'expired']]);
  // re-running enable changes nothing
  const again = await act(w, id, 'enable', { reopen: true });
  assert.deepEqual(await again.json(), { status: 'enabled', replayed: false, already_enabled: true, reopened: 0, skipped_expired: 0, skipped_changed: 0 });
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.enable'"), 1);
  // posting works again
  const p2 = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd', closing: '2026-12-20' }), ...at(w) }));
  assert.equal(p2.status, 201, await p2.clone().text());
  // no row was ever deleted
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers WHERE id = ?1', id), 1);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM jobs WHERE employer_id = ?1', id), 4);
});

test('enable without reopen reopens nothing; a job changed after the disable is left alone; the contact cannot post while disabled', async () => {
  const w = await world();
  const c = await createCompany(w);
  const id = c.employer_id;
  const a = addJob(w, id, 'ie:gj:00000000-0000-4000-8000-0000000000a1');
  const b = addJob(w, id, 'ie:gj:00000000-0000-4000-8000-0000000000b1');
  await act(w, id, 'disable');
  // the contact signs in and tries to post: refused (403), not "pending"
  const ip = { 'CF-Connecting-IP': '203.0.113.71' };
  await w.fetch(new Request('https://greenjobs.ie/ie/account/sign-in', { method: 'POST', body: JSON.stringify({ email: CONTACT }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  const mailWithLink = w.mail.calls.find((m) => /verify\?t=/.test(m.payload.text));
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(mailWithLink.payload.text)[1]);
  const v = await w.fetch(new Request('https://greenjobs.ie/ie/account/verify', { method: 'POST', body: JSON.stringify({ t }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const post = () => w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { method: 'POST',
    body: JSON.stringify({ title: 'Tidal Analyst', location: 'Cork', description: 'Analyse tidal resource data for projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
    headers: { Cookie: cookie, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), ...ip } }));
  const refused = await post();
  assert.equal(refused.status, 403);
  assert.equal((await refused.json()).error, 'forbidden');
  // staff closes b and edits it while disabled: b is no longer "as the disable left it"
  w.db.sqlite.prepare("UPDATE jobs SET closed_at = '2026-11-07T11:00:00Z' WHERE id = ?1").run(b);
  assert.equal((await act(w, id, 'enable', {})).status, 400, 'reopen must be chosen (true or false)');
  const e = await act(w, id, 'enable', { reopen: false });
  assert.deepEqual(await e.json(), { status: 'enabled', replayed: false, already_enabled: false, reopen: false, reopened: 0, skipped_expired: 0, skipped_changed: 0, not_reopened: 2 });
  assert.equal(w.db.q('SELECT status FROM jobs WHERE id = ?1', a)[0].status, 'closed');
  assert.equal((await post()).status, 201, 'the contact can post again');
  // a later disable + enable with reopen: only that disable's jobs (the new one), never the earlier ones
  await act(w, id, 'disable');
  w.db.sqlite.prepare("UPDATE jobs SET closed_at = 'x' WHERE id = ?1").run(b);
  const e2 = await (await act(w, id, 'enable', { reopen: true })).json();
  assert.equal(e2.reopened, 1);
  assert.equal(w.db.q('SELECT status FROM jobs WHERE id = ?1', a)[0].status, 'closed', 'closed by the FIRST disable, not reopened by the second enable');
  // guards on disable / enable
  assert.equal((await act(w, id, 'disable', {}, { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await act(w, id, 'disable', {}, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await act(w, id, 'enable', { reopen: true }, { idem: null })).status, 400);
  assert.equal((await act(w, id, 'disable', {}, { host: 'greenjobs.co.uk' })).status, 404);
});

// Operator QA on staging, 10 Dec 2026: "the search button doesn't work always". Measured on the staging database: the
// unfiltered IE list read 4,706,105 rows in 13.8 s (the live-jobs count scanned the jobs table once per company) and the
// next requests were refused as overloaded. Migration 0021 adds jobs (employer_id, status); after it the same query read
// 1,048 rows in 1 ms.
test('company list: the live-jobs count uses the (employer_id, status) index, never a jobs table scan (query plan)', async () => {
  const w = await world();
  await createCompany(w);
  for (const qs of ['', '?q=tidal']) {
    w.db.log.length = 0;
    assert.equal((await get(w, `/api/admin/companies${qs}`)).status, 200);
    const sqls = w.db.log.filter((x) => /FROM jobs/.test(x) && /employers/.test(x));
    assert.ok(sqls.length >= 1, `the list query with the jobs count ran for "${qs}"`);
    for (const sql of sqls) {
      const params = (sql.match(/\?\d+/g) || []).reduce((m, p) => Math.max(m, Number(p.slice(1))), 0);
      const plan = w.db.sqlite.prepare(`EXPLAIN QUERY PLAN ${sql}`).all(...Array(params).fill(null)).map((x) => x.detail).join(' | ');
      assert.match(plan, /jobs_employer_status/, `jobs count walks the index: ${plan}`);
      assert.doesNotMatch(plan, /\bSCAN (jobs|j)\b(?! USING)/, `no jobs table scan: ${plan}`);
    }
  }
});

test('migration 0021 is additive, has its down file and is in schema.sql', () => {
  const line = 'CREATE INDEX IF NOT EXISTS jobs_employer_status ON jobs (employer_id, status);';
  const up = readFileSync(resolve(MIGRATIONS_DIR, '0021_jobs_employer_index.sql'), 'utf8').replace(/--[^\n]*/g, '').trim();
  assert.equal(up, line);
  assert.ok(readFileSync(resolve(MIGRATIONS_DIR, '../migrations_down/0021_jobs_employer_index.down.sql'), 'utf8').includes('DROP INDEX IF EXISTS jobs_employer_status'));
  assert.ok(readFileSync(SCHEMA_PATH, 'utf8').includes(line));
});

// Same QA: "edit doesn't do anything" (the form opened below a long table, out of view), "disable says it will disable
// but the page still shows the company" (the row must stay, marked Disabled, with Edit and Enable only), machine wording.
test('companies page script: Edit and Enable bring the form into view; a failed load says so plainly; no machine wording', async () => {
  const w = await world();
  const page = await (await get(w, '/admin/companies.js')).text();
  assert.match(page, /scrollIntoView\(\{ ?block: ?'start'/);
  assert.match(page, /const show = /);
  assert.doesNotThrow(() => new Function(page), 'the page script parses');
  assert.match(page, /The company list did not load/);
  assert.match(page, / is now disabled/);
  assert.match(page, /showModal\(\)/);
  assert.doesNotMatch(page, /\bconfirm\(|\balert\(|encodeURIComponent\(c\.id\)/, 'no browser-native boxes; the id goes in the path as it is');
  assert.match(page, /internal: '[a-z][^'_]{20,}'/, 'a server fault has a plain sentence');
  assert.match(page, /network: '[a-z][^'_]{20,}'/, 'a lost connection has a plain sentence');
});

test('posting page styles: anything marked hidden is not displayed (the stored description field showed as a big empty box)', async () => {
  const w = await world();
  const page = await (await get(w, '/admin/')).text();
  const css = page.includes('[hidden]') ? page : await (await get(w, '/admin/console.css')).text();
  const hid = css.indexOf('[hidden]{display:none!important}');
  assert.ok(hid >= 0, 'the hidden rule is served');
  assert.match(page, /<textarea[^>]*id="desc"[^>]*hidden/, 'the stored description field is marked hidden');
});

test('company id in the path as a browser sends it (percent-encoded colons): edit, disable and enable all work', async () => {
  // Operator QA 11 Dec 2026: the page built the path with encodeURIComponent, the router matched literal colons only,
  // so every Save / Disable / Enable answered 404 "company not found". Both spellings must reach the same company.
  const w = await world();
  const { employer_id: id } = await createCompany(w);
  const enc = encodeURIComponent(id);
  assert.notEqual(enc, id);
  assert.equal((await edit(w, enc, { company_name: 'Tidal Power Two Ltd' })).status, 200);
  assert.equal(n(w, "SELECT COUNT(*) n FROM employers WHERE id = ?1 AND name = 'Tidal Power Two Ltd'", id), 1);
  assert.equal((await act(w, enc, 'disable')).status, 200);
  assert.equal(n(w, 'SELECT COUNT(*) n FROM employer_status WHERE employer_id = ?1 AND disabled = 1', id), 1);
  assert.equal((await act(w, enc, 'enable', { reopen: false })).status, 200);
  assert.equal(n(w, 'SELECT COUNT(*) n FROM employer_status WHERE employer_id = ?1 AND disabled = 1', id), 0);
  assert.equal((await edit(w, '%E0%A4%A', {})).status, 404, 'a malformed escape is a plain 404, never a crash');
});
